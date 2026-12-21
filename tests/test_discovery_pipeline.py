"""Integration tests for InternshipDiscoveryEngine pipeline and Opportunity repository."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import httpx

from app.config.settings import Settings
from app.database.repositories.activity_repo import (
    list_agent_executions,
    list_errors,
    set_system_flag,
)
from app.database.repositories.opportunity_repo import (
    delete_opportunity,
    list_opportunities,
    update_opportunity_status,
)
from app.database.session import dispose_engines, session_scope
from app.logging_system.activity_logger import ActivityLogger
from app.services.discovery.nvidia_extractor import NvidiaOpportunityExtractor
from app.services.discovery.pipeline import InternshipDiscoveryEngine
from app.services.discovery.tavily_client import TavilySearchClient


def _test_settings(tmp_path: Path, db_url: str, **overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        data_dir=tmp_path / "data",
        logs_dir=tmp_path / "logs",
        database_url=db_url,
        discovery_min_request_interval_sec=0.0,
        **overrides,  # type: ignore[arg-type]
    )


def test_mock_discovery_persists_deduplicates_and_survives_restart(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = InternshipDiscoveryEngine(settings=cfg)
    ref_day = date(2026, 12, 21)

    with session_scope(temp_db_url) as session:
        res1 = engine.run(session, mode="mock", today=ref_day)
        assert res1.mode == "mock"
        assert res1.paused is False
        assert res1.search_results_received == 6
        assert res1.opportunities_saved == 5  # 6th item is a tracking-param duplicate
        assert res1.duplicates_skipped == 1
        assert res1.expired_flagged == 1
        assert res1.errors == []

        # Second run must be completely idempotent (0 new rows, 5+1 skipped).
        res2 = engine.run(session, mode="mock", today=ref_day)
        assert res2.opportunities_saved == 0
        assert res2.duplicates_skipped == 6

    # Simulate process restart and verify persistence & real-event reporting
    dispose_engines()
    with session_scope(temp_db_url) as session:
        rows = list_opportunities(session, sort_by="score_desc")
        assert len(rows) == 5
        assert all(r.verification_status == "unverified" for r in rows)
        assert all("[MOCK TEST DATA]" in r.uncertainty_notes for r in rows)
        assert rows[0].company_name == "Noida AI Labs (MOCK)"
        assert rows[0].relevance_score >= 85.0
        assert rows[0].eligibility_status == "eligible"

        # Filter tests
        paid = list_opportunities(session, paid_only=True)
        assert len(paid) == 3
        ineligible = list_opportunities(session, eligibility_status="ineligible")
        assert len(ineligible) == 1
        search_noida = list_opportunities(session, search="Noida")
        assert len(search_noida) == 1

        # Status update & delete
        updated = update_opportunity_status(session, rows[0].id, "Shortlisted")
        assert updated is not None and updated.application_status == "Shortlisted"
        assert delete_opportunity(session, rows[-1].id) is True
        assert len(list_opportunities(session)) == 4

        # Activity log recorded both runs
        execs = list_agent_executions(session, agent_name="internship_discovery")
        assert len(execs) == 2

        # Daily report counts real persisted rows (4 left after deleting 1)
        daily = ActivityLogger().generate_daily_report(session)
        assert daily.internships_discovered == 4


def test_live_discovery_without_api_keys_fails_honestly_without_mock_fallback(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(
        tmp_path,
        temp_db_url,
        tavily_api_key=None,
        nvidia_api_key=None,
    )
    engine = InternshipDiscoveryEngine(settings=cfg)
    with session_scope(temp_db_url) as session:
        res = engine.run(session, mode="live")
        assert res.opportunities_saved == 0
        assert len(res.errors) == 1
        assert "TAVILY_API_KEY" in res.errors[0]
        assert list_opportunities(session) == []
        errs = list_errors(session)
        assert len(errs) == 1
        assert errs[0].error_type == "MissingCredentialError"


def test_live_discovery_with_mocked_http_handles_verified_and_partial_errors(
    temp_db_url: str, tmp_path: Path
) -> None:
    ref_day = date(2026, 12, 21)
    deadline_str = (ref_day + timedelta(days=18)).isoformat()

    def tavily_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "AI/ML Summer Intern — DRDO Lab",
                        "url": "https://drdo.gov.in/careers/ai-intern-2027",
                        "content": f"2-month paid AI internship in Delhi NCR. Open to 2nd year B.Tech CSE. INR 15,000/month. Deadline {deadline_str}.",
                    },
                    {
                        "title": "Senior Staff Engineer (Full-time)",
                        "url": "https://corp.example.org/careers/staff-eng",
                        "content": "Full-time role requiring 10 years experience.",
                    },
                    {
                        "title": "Broken Extract Intern",
                        "url": "https://broken.example.org/careers/intern",
                        "content": "Intern opening",
                    },
                ]
            },
        )

    def nvidia_handler(req: httpx.Request) -> httpx.Response:
        body = req.content.decode("utf-8")
        if "broken.example.org" in body:
            return httpx.Response(500, text="upstream error")
        if "staff-eng" in body:
            payload = {
                "is_internship": False,
                "company_name": "Corp",
                "position": "Senior Staff Engineer",
            }
        else:
            payload = {
                "is_internship": True,
                "company_name": "DRDO Lab",
                "position": "AI/ML Summer Intern",
                "description": "2-month paid AI internship in Delhi NCR.",
                "official_apply_url": "https://drdo.gov.in/careers/ai-intern-2027",
                "deadline": deadline_str,
                "duration": "2 months",
                "stipend": "INR 15,000/month",
                "is_paid": True,
                "location": "Delhi NCR",
                "work_mode": "Onsite",
                "eligibility_text": "Open to 2nd year B.Tech CSE.",
                "required_skills": ["Python", "Machine Learning"],
                "start_window_hint": "May–June 2027",
                "uncertainty_flags": [],
            }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})

    cfg = _test_settings(
        tmp_path,
        temp_db_url,
        tavily_api_key="tvly-fakekey123456",
        nvidia_api_key="nvapi-fakekey123456",
        discovery_max_retries=0,
    )
    tavily = TavilySearchClient(
        cfg.tavily_api_key,
        min_interval_sec=0.0,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(tavily_handler)),
    )
    extractor = NvidiaOpportunityExtractor(
        cfg.nvidia_api_key,
        min_interval_sec=0.0,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(nvidia_handler)),
    )
    engine = InternshipDiscoveryEngine(settings=cfg, tavily_client=tavily, extractor=extractor)

    with session_scope(temp_db_url) as session:
        res = engine.run(session, queries=["DRDO AI internship"], mode="live", today=ref_day)
        assert res.opportunities_saved == 1
        assert res.non_internships_skipped == 1
        assert len(res.errors) == 1

        saved = list_opportunities(session)
        assert len(saved) == 1
        assert saved[0].verification_status == "verified"
        assert saved[0].source_url == "https://drdo.gov.in/careers/ai-intern-2027"
        assert saved[0].eligibility_status == "eligible"

        execs = list_agent_executions(session, agent_name="internship_discovery")
        assert execs[0].execution_status == "partial"


def test_discovery_respects_global_pause_flag(temp_db_url: str, tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = InternshipDiscoveryEngine(settings=cfg)
    with session_scope(temp_db_url) as session:
        set_system_flag(session, "system_paused", "true")
        res = engine.run(session, mode="mock")
        assert res.paused is True
        assert res.opportunities_saved == 0
        assert list_opportunities(session) == []
        execs = list_agent_executions(session, agent_name="internship_discovery")
        assert execs[0].execution_status == "skipped"
