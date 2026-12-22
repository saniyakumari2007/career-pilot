"""Integration tests for RecruiterResearchEngine pipeline, collisions, and rollback safety."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.config.settings import Settings
from app.database.models import Opportunity
from app.database.repositories.activity_repo import (
    list_agent_executions,
    list_errors,
    set_system_flag,
)
from app.database.repositories.company_repo import create_company
from app.database.repositories.company_research_repo import get_history_by_company
from app.database.repositories.recruiter_repo import (
    get_recruiters_by_company,
    list_recruiters,
)
from app.database.session import dispose_engines, session_scope
from app.services.discovery.tavily_client import TavilySearchClient
from app.services.recruiter_research.pipeline import RecruiterResearchEngine
from app.services.recruiter_research.recruiter_extractor import NvidiaRecruiterExtractor
from app.utils.security import compute_dedup_key


def _test_settings(tmp_path: Path, db_url: str, **overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        data_dir=tmp_path / "data",
        logs_dir=tmp_path / "logs",
        database_url=db_url,
        discovery_min_request_interval_sec=0.0,
        discovery_max_retries=0,
        **overrides,  # type: ignore[arg-type]
    )


def test_mock_recruiter_research_persists_skips_fresh_and_deduplicates_reruns(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = RecruiterResearchEngine(settings=cfg)

    with session_scope(temp_db_url) as session:
        c = create_company(
            session,
            name="Noida GenAI Labs (MOCK)",
            website_url="https://noida-genai.example.test",
            domain="noida-genai.example.test",
        )
        opp = Opportunity(
            dedup_key=compute_dedup_key("Noida GenAI Labs", "GenAI Intern", "https://noida-genai.example.test/1"),
            company_id=c.id,
            company_name=c.name,
            position="GenAI Intern",
            relevance_score=92.0,
        )
        session.add(opp)
        session.flush()
        cid, opp_id = c.id, opp.id

        # Run 1
        r1 = engine.research_for_companies(session, [cid], mode="mock")
        assert r1.recruiters_created == 2
        assert r1.errors == []

        # Run 2 without force_refresh skips via freshness window
        r2 = engine.research_for_companies(session, [cid], mode="mock")
        assert r2.companies_skipped_fresh == 1
        assert r2.recruiters_created == 0

        # Run 3 with force_refresh detects duplicates across runs without duplicating rows
        r3 = engine.research_for_companies(session, [cid], mode="mock", force_refresh=True)
        assert r3.recruiters_created == 0
        assert r3.duplicates_skipped == 2

    dispose_engines()
    with session_scope(temp_db_url) as session:
        recs = get_recruiters_by_company(session, cid)
        assert len(recs) == 2
        assert all(r.opportunity_id == opp_id for r in recs)
        assert all(r.verification_status == "unverified" for r in recs)
        hist = get_history_by_company(session, cid)
        assert len(hist) == 2
        assert all(h.research_type == "recruiter_research" for h in hist)


def test_similar_names_with_different_identities_are_preserved_separately(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)

    with session_scope(temp_db_url) as session:
        c = create_company(session, name="BigTech India", website_url="https://bigtech.in", domain="bigtech.in")
        cid = c.id

    def tavily_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "Talent Team", "url": "https://bigtech.in/careers/team", "content": "Amit Sharma - Technical Recruiter"},
                    {"title": "AI Lab", "url": "https://bigtech.in/research/people", "content": "Amit Sharma - Research Scientist"},
                ]
            },
        )

    def nvidia_handler(_req: httpx.Request) -> httpx.Response:
        payload = {
            "contacts": [
                {
                    "name": "Amit Sharma",
                    "role": "Technical Recruiter",
                    "company_name": "BigTech India",
                    "source_url": "https://bigtech.in/careers/team",
                    "has_current_employment_signal": True,
                },
                {
                    "name": "Amit Sharma",
                    "role": "Research Scientist",
                    "company_name": "BigTech India",
                    "source_url": "https://bigtech.in/research/people",
                    "has_current_employment_signal": True,
                },
            ]
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})

    engine = RecruiterResearchEngine(
        settings=cfg,
        tavily_client=TavilySearchClient("tvly-ok123456", min_interval_sec=0.0, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(tavily_handler))),
        extractor=NvidiaRecruiterExtractor("nvapi-ok123456", min_interval_sec=0.0, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(nvidia_handler))),
    )
    with session_scope(temp_db_url) as session:
        res = engine.research_for_companies(session, [cid], mode="live")
        assert res.recruiters_created == 2
        assert res.collisions_preserved == 1
        recs = get_recruiters_by_company(session, cid)
        assert len(recs) == 2
        assert {r.role for r in recs} == {"Technical Recruiter", "Research Scientist"}


def test_live_mode_missing_keys_aborts_loudly_and_paused_skips(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url, tavily_api_key=None, nvidia_api_key=None)
    engine = RecruiterResearchEngine(settings=cfg)

    with session_scope(temp_db_url) as session:
        c = create_company(session, name="Live Co", website_url="https://liveco.in")
        res = engine.research_for_companies(session, [c.id], mode="live")
        assert res.recruiters_created == 0
        assert any("TAVILY_API_KEY" in e for e in res.errors)
        assert len(list_errors(session)) == 1

        set_system_flag(session, "system_paused", "true")
        res_paused = engine.research_for_companies(session, [c.id], mode="mock")
        assert res_paused.paused is True
        execs = list_agent_executions(session, agent_name="recruiter_research")
        assert execs[0].execution_status == "skipped"


def test_research_failure_and_database_rollback(temp_db_url: str, tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    with session_scope(temp_db_url) as session:
        c = create_company(session, name="Err Co", website_url="https://errco.in")
        cid = c.id

    def fail_tavily(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="server error")

    engine_err = RecruiterResearchEngine(
        settings=cfg,
        tavily_client=TavilySearchClient("tvly-ok123456", min_interval_sec=0.0, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(fail_tavily))),
        extractor=NvidiaRecruiterExtractor("nvapi-ok123456", min_interval_sec=0.0, max_retries=0),
    )
    with session_scope(temp_db_url) as session:
        res = engine_err.research_for_companies(session, [cid], mode="live")
        assert len(res.errors) == 1
        hist = get_history_by_company(session, cid)
        assert len(hist) == 1 and hist[0].research_status == "failed"

    # DB failure rolls back cleanly
    engine_mock = RecruiterResearchEngine(settings=cfg)
    with patch(
        "app.services.recruiter_research.pipeline.save_research_history",
        side_effect=SQLAlchemyError("db failure"),
    ):
        with pytest.raises(SQLAlchemyError):
            with session_scope(temp_db_url) as session:
                engine_mock.research_for_companies(session, [cid], mode="mock")

    with session_scope(temp_db_url) as session:
        assert list_recruiters(session) == []
