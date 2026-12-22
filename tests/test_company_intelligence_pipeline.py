"""Integration tests for CompanyIntelligenceEngine pipeline and data-preservation guarantees."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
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
from app.database.repositories.company_repo import (
    create_company,
    get_company_by_id,
    list_companies,
)
from app.database.repositories.company_research_repo import get_history_by_company
from app.database.session import dispose_engines, session_scope
from app.services.company_intelligence.company_extractor import NvidiaCompanyExtractor
from app.services.company_intelligence.pipeline import CompanyIntelligenceEngine
from app.services.discovery.tavily_client import TavilySearchClient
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


def test_mock_company_research_persists_skips_fresh_and_refreshes(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = CompanyIntelligenceEngine(settings=cfg)

    with session_scope(temp_db_url) as session:
        res1 = engine.research_companies(session, mode="mock")
        assert res1.mode == "mock"
        assert res1.companies_created == 3
        assert res1.companies_failed == 0
        assert len(res1.company_ids) == 3

        # Second run within freshness window skips all 3
        res2 = engine.research_companies(session, mode="mock")
        assert res2.companies_created == 0
        assert res2.companies_updated == 0
        assert res2.companies_skipped_fresh == 3

        # Force refresh updates and increments research_version
        res3 = engine.research_companies(session, ["DRDO CAIR (MOCK)"], mode="mock", force_refresh=True)
        assert res3.companies_updated == 1
        comp = get_company_by_id(session, res3.company_ids[0])
        assert comp is not None and comp.research_version == 2

    dispose_engines()
    with session_scope(temp_db_url) as session:
        comps = list_companies(session)
        assert len(comps) == 3
        assert all(c.verification_status == "unverified" for c in comps)
        drdo = next(c for c in comps if "DRDO" in c.name)
        hist = get_history_by_company(session, drdo.id)
        assert len(hist) == 2
        execs = list_agent_executions(session, agent_name="company_intelligence")
        assert len(execs) == 3


def test_live_mode_missing_keys_aborts_without_mock_fallback(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url, tavily_api_key=None, nvidia_api_key=None)
    engine = CompanyIntelligenceEngine(settings=cfg)
    with session_scope(temp_db_url) as session:
        res = engine.research_companies(session, ["Sarvam AI"], mode="live")
        assert res.companies_created == 0
        assert len(res.errors) == 1
        assert "TAVILY_API_KEY" in res.errors[0]
        assert list_companies(session) == []
        errs = list_errors(session)
        assert len(errs) == 1 and errs[0].error_type == "MissingCredentialError"


def test_live_mocked_http_verifies_company_and_links_opportunity(
    temp_db_url: str, tmp_path: Path
) -> None:
    with session_scope(temp_db_url) as session:
        opp = Opportunity(
            dedup_key=compute_dedup_key("Sarvam AI", "GenAI Intern", "https://sarvam.ai/careers/genai"),
            company_name="Sarvam AI",
            position="GenAI Intern",
            official_apply_url="https://sarvam.ai/careers/genai",
        )
        session.add(opp)
        session.flush()
        opp_id = opp.id

    def tavily_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "Sarvam AI", "url": "https://sarvam.ai/", "content": "AI startup building sovereign LLMs in Bengaluru."},
                    {"title": "Sarvam Careers", "url": "https://sarvam.ai/careers", "content": "Hiring ML & GenAI interns."},
                ]
            },
        )

    def nvidia_handler(_req: httpx.Request) -> httpx.Response:
        payload = {
            "name": "Sarvam AI",
            "website_url": "https://sarvam.ai/",
            "careers_url": "https://sarvam.ai/careers",
            "organization_category": "startup",
            "primary_products": "Sovereign Indian LLMs and voice AI.",
            "ai_ml_activities": "Foundation models, NLP, RAG.",
            "research_activities": "Multilingual LLM pretraining.",
            "technical_domains": ["LLMs", "NLP", "Generative AI"],
            "relevant_departments": ["Research", "Applied AI"],
            "locations": ["Bengaluru"],
            "headquarters_location": "Bengaluru",
            "recruitment_info": "Careers portal.",
            "hiring_signals": ["ML & GenAI intern openings"],
            "internship_availability": "confirmed_available",
            "internship_information": "Hiring ML & GenAI interns.",
            "source_urls": ["https://sarvam.ai/", "https://sarvam.ai/careers"],
            "uncertainty_flags": [],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})

    cfg = _test_settings(tmp_path, temp_db_url, tavily_api_key="tvly-test123", nvidia_api_key="nvapi-test123")
    engine = CompanyIntelligenceEngine(
        settings=cfg,
        tavily_client=TavilySearchClient("tvly-test123", min_interval_sec=0.0, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(tavily_handler))),
        extractor=NvidiaCompanyExtractor("nvapi-test123", min_interval_sec=0.0, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(nvidia_handler))),
    )

    with session_scope(temp_db_url) as session:
        res = engine.research_companies(session, ["Sarvam AI"], mode="live")
        assert res.companies_created == 1
        assert res.opportunities_linked == 1
        comp = get_company_by_id(session, res.company_ids[0])
        assert comp is not None
        assert comp.verification_status == "verified"
        assert comp.internship_availability == "confirmed_available"
        linked_opp = session.get(Opportunity, opp_id)
        assert linked_opp is not None and linked_opp.company_id == comp.id


def test_failed_and_partial_refresh_preserve_existing_verified_data(
    temp_db_url: str, tmp_path: Path
) -> None:
    old_ts = datetime.now(timezone.utc) - timedelta(days=30)
    with session_scope(temp_db_url) as session:
        comp = create_company(
            session,
            name="Verified Labs",
            website_url="https://verifiedlabs.in",
            careers_url="https://verifiedlabs.in/careers",
            organization_category="startup",
            primary_products="Verified RAG Engine",
            internship_availability="confirmed_available",
            verification_status="verified",
            research_status="completed",
            last_researched_at=old_ts,
        )
        cid = comp.id

    # 1. Empty search results -> failed refresh MUST NOT overwrite verified data or last_researched_at
    def empty_tavily(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": []})

    cfg = _test_settings(tmp_path, temp_db_url, tavily_api_key="tvly-test123", nvidia_api_key="nvapi-test123")
    engine_empty = CompanyIntelligenceEngine(
        settings=cfg,
        tavily_client=TavilySearchClient("tvly-test123", min_interval_sec=0.0, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(empty_tavily))),
        extractor=NvidiaCompanyExtractor("nvapi-test123", min_interval_sec=0.0, max_retries=0),
    )

    with session_scope(temp_db_url) as session:
        res = engine_empty.research_companies(session, ["Verified Labs"], mode="live")
        assert res.companies_failed == 1
        c = get_company_by_id(session, cid)
        assert c is not None
        assert c.research_status == "failed"
        assert c.primary_products == "Verified RAG Engine"
        assert c.verification_status == "verified"
        assert c.internship_availability == "confirmed_available"
        assert c.last_researched_at is not None and c.last_researched_at.replace(tzinfo=timezone.utc) == old_ts
        hist = get_history_by_company(session, cid)
        assert len(hist) == 1 and hist[0].research_status == "failed"


def test_paused_system_skips_company_research(temp_db_url: str, tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = CompanyIntelligenceEngine(settings=cfg)
    with session_scope(temp_db_url) as session:
        set_system_flag(session, "system_paused", "true")
        res = engine.research_companies(session, mode="mock")
        assert res.paused is True
        assert res.companies_created == 0
        assert list_companies(session) == []
        execs = list_agent_executions(session, agent_name="company_intelligence")
        assert execs[0].execution_status == "skipped"


def test_database_failure_rolls_back_cleanly(temp_db_url: str, tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = CompanyIntelligenceEngine(settings=cfg)
    with patch(
        "app.services.company_intelligence.pipeline.save_research_history",
        side_effect=SQLAlchemyError("simulated db failure"),
    ):
        with pytest.raises(SQLAlchemyError):
            with session_scope(temp_db_url) as session:
                engine.research_companies(session, ["DRDO CAIR (MOCK)"], mode="mock")

    # Transaction rolled back: no partial company left in DB
    with session_scope(temp_db_url) as session:
        assert list_companies(session) == []
