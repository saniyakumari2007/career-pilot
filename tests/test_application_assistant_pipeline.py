"""Pipeline tests for Milestone 6 ApplicationAssistantEngine, DeadlineMonitor, and pause safeguards."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from app.config.settings import Settings
from app.database.models import Opportunity
from app.database.repositories.activity_repo import set_system_flag
from app.database.repositories.application_repo import get_application_by_id
from app.database.repositories.company_repo import create_company
from app.database.session import dispose_engines, init_db, session_scope
from app.services.application_assistant.deadline_monitor import monitor_application_deadlines
from app.services.application_assistant.pipeline import (
    ApplicationAssistantEngine,
    get_application_research_context,
)
from app.utils.security import compute_dedup_key


def _setup_db(tmp_path: Path, name: str) -> str:
    db_path = tmp_path / name
    url = f"sqlite:///{db_path.as_posix()}"
    init_db(database_url=url)
    return url


def test_prepare_from_opportunity_and_pause_guard(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m6_pipe.db")
    cfg = Settings(database_url=url, app_timezone="Asia/Kolkata")
    try:
        with session_scope(url) as session:
            comp = create_company(
                session,
                name="DeepMind India Lab",
                ai_ml_activities="LLM and Agentic AI research",
            )
            opp = Opportunity(
                dedup_key=compute_dedup_key("opp", "deepmind", "rag-intern"),
                company_id=comp.id,
                company_name="DeepMind India Lab",
                position="RAG & Agentic AI Intern",
                description="2-month B.Tech CSE internship in Noida for May-June 2027 using Python, LLM, RAG, and LangGraph.",
                eligibility_text="Currently enrolled in B.Tech CSE 2nd or 3rd year. Minimum CGPA 8.0.",
                location="Noida",
                duration="2 months",
                official_apply_url="https://deepmind.example.test/apply",
                source_url="https://deepmind.example.test/apply",
                deadline=date(2027, 4, 10),
            )
            session.add(opp)
            session.flush()

            engine = ApplicationAssistantEngine(settings=cfg)
            res = engine.prepare_from_opportunity(session, opp.id, is_mock=True)
            assert res.created is True
            assert res.status == "Preparing"
            assert res.eligibility.result == "Eligible"
            assert res.resume_match.match_score > 60.0
            assert "DeepMind India Lab" in res.preparation.cover_letter_draft

            # Second run reuses existing application (dedup)
            res2 = engine.prepare_from_opportunity(session, opp.id, is_mock=True)
            assert res2.created is False
            assert res2.application_id == res.application_id

            app_row = get_application_by_id(session, res.application_id)
            assert app_row is not None
            ctx = get_application_research_context(session, app_row)
            assert ctx["company"] is not None
            assert ctx["company"].id == comp.id

            # System pause blocks preparation
            set_system_flag(session, "system_paused", "true")
            with pytest.raises(RuntimeError, match="paused"):
                engine.prepare_manual_application(
                    session,
                    company_name="Paused Corp",
                    position="AI Intern",
                )
    finally:
        dispose_engines()


def test_deadline_monitor_kolkata_timezone_and_dedup(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m6_dl.db")
    cfg = Settings(
        database_url=url,
        app_timezone="Asia/Kolkata",
        application_reminder_days="7,3,1,0",
    )
    try:
        with session_scope(url) as session:
            engine = ApplicationAssistantEngine(settings=cfg)
            # 2026-12-24 20:00 UTC == 2026-12-25 01:30 IST (Asia/Kolkata)
            now_utc = datetime(2026, 12, 24, 20, 0, tzinfo=timezone.utc)

            # Approaching: 2026-12-27 -> 2 days from 2026-12-25 IST (matches offset 3)
            r_soon = engine.prepare_manual_application(
                session,
                company_name="Soon Corp",
                position="ML Intern",
                deadline=date(2026, 12, 27),
                is_mock=True,
            )
            # Expired: 2026-12-24 -> -1 day from 2026-12-25 IST
            r_exp = engine.prepare_manual_application(
                session,
                company_name="Past Corp",
                position="NLP Intern",
                deadline=date(2026, 12, 24),
                is_mock=True,
            )
            # Missing deadline
            r_miss = engine.prepare_manual_application(
                session,
                company_name="Unknown Corp",
                position="Python Intern",
                deadline=None,
                is_mock=True,
            )

            dl1 = monitor_application_deadlines(session, settings=cfg, now_utc=now_utc)
            assert len(dl1.approaching_alerts) == 1
            assert dl1.approaching_alerts[0].application_id == r_soon.application_id
            assert dl1.approaching_alerts[0].offset_days == 3
            assert r_exp.application_id in dl1.expired_updated
            assert r_miss.application_id in dl1.missing_deadlines

            exp_row = get_application_by_id(session, r_exp.application_id)
            assert exp_row is not None and exp_row.status == "Expired"

            # Re-running at the same time must NOT duplicate the 3-day reminder
            dl2 = monitor_application_deadlines(session, settings=cfg, now_utc=now_utc)
            assert dl2.approaching_alerts == []
    finally:
        dispose_engines()
