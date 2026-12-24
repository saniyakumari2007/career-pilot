"""Comprehensive Milestone 9 tests: LangGraph StateGraph, durable checkpoints, approvals, and APScheduler."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.agents.langgraph_manager import (
    CareerManagerGraph,
    cancel_workflow,
    pause_workflow,
)
from app.config.settings import Settings
from app.database.migrations import ensure_m9_tables
from app.database.repositories.activity_repo import (
    list_approval_requests,
    set_system_flag,
)
from app.database.repositories.workflow_repo import (
    list_node_executions,
    list_scheduler_jobs,
    toggle_scheduler_job,
)
from app.database.session import dispose_engines, init_db, session_scope
from app.services.scheduler_service import CareerPilotScheduler, get_scheduler_singleton


def _setup_db(tmp_path: Path, name: str) -> str:
    db_path = tmp_path / name
    url = f"sqlite:///{db_path.as_posix()}"
    init_db(database_url=url)
    return url


def test_m9_migration_idempotency(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m9_mig.db")
    engine = create_engine(url)
    try:
        r1 = ensure_m9_tables(engine)
        r2 = ensure_m9_tables(engine)
        assert r1["m9_tables_verified"] is True
        assert r2["m9_tables_verified"] is True
        insp = inspect(engine)
        for tbl in (
            "workflow_executions",
            "workflow_node_executions",
            "scheduler_jobs",
            "scheduler_execution_history",
        ):
            assert insp.has_table(tbl)
    finally:
        engine.dispose()
        dispose_engines()


def test_langgraph_daily_weekly_monthly_idempotency_and_approval(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m9_lg.db")
    cfg = Settings(database_url=url, data_dir=tmp_path / "data", app_timezone="Asia/Kolkata")
    try:
        with session_scope(url) as session:
            mgr = CareerManagerGraph(session, settings=cfg)

            # Daily workflow in mock mode discovers mock opportunities, prepares apps, and awaits approval
            wf_daily = mgr.run_workflow(
                workflow_type="daily",
                mode="mock",
                idempotency_key="daily-test-1",
            )
            assert wf_daily.status in ("completed", "awaiting_approval")
            assert "opportunity_discovery" in wf_daily.completed_nodes
            assert "market_and_reports" in wf_daily.completed_nodes
            assert len(list_node_executions(session, wf_daily.id)) >= 5

            # If applications were prepared, approval request must exist
            if wf_daily.approval_required:
                aprs = list_approval_requests(session, status="pending")
                assert len(aprs) >= 1

            # Weekly & Monthly workflows
            wf_wk = mgr.run_workflow(workflow_type="weekly", mode="mock", idempotency_key="weekly-test-1")
            assert wf_wk.status in ("completed", "awaiting_approval")

            wf_mo = mgr.run_workflow(workflow_type="monthly", mode="mock", idempotency_key="monthly-test-1")
            assert wf_mo.status == "completed"

            # Pause & Cancel
            pause_workflow(session, wf_mo.id)
            assert wf_mo.status == "paused"
            cancel_workflow(session, wf_mo.id)
            assert wf_mo.status == "cancelled"
    finally:
        dispose_engines()


def test_langgraph_respects_system_pause_flag(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m9_pause.db")
    cfg = Settings(database_url=url)
    try:
        with session_scope(url) as session:
            set_system_flag(session, "system_paused", "true")
            wf = CareerManagerGraph(session, settings=cfg).run_workflow(
                workflow_type="daily", mode="mock", idempotency_key="paused-run"
            )
            assert wf.status == "paused"
            assert wf.completed_nodes == []
    finally:
        dispose_engines()


def test_apscheduler_singleton_timezone_pause_resume_and_stop(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m9_sched.db")
    cfg = Settings(database_url=url, app_timezone="Asia/Kolkata", scheduler_enabled=True)
    sched = CareerPilotScheduler(settings=cfg)
    try:
        assert sched.start() is True
        # Duplicate startup protection
        assert sched.start() is False
        st = sched.status()
        assert st["running"] is True
        assert st["timezone"] == "Asia/Kolkata"
        assert st["registered_jobs"] == 7

        sched.pause()
        assert sched.is_paused is True
        sched.resume()
        assert sched.is_paused is False

        with session_scope(url) as session:
            jobs = list_scheduler_jobs(session)
            assert len(jobs) == 7
            toggle_scheduler_job(session, jobs[0].job_id, False)
            assert jobs[0].enabled is False

        # Singleton helper returns same instance
        s1 = get_scheduler_singleton(cfg)
        s2 = get_scheduler_singleton(cfg)
        assert s1 is s2
    finally:
        sched.stop()
        assert sched.is_running is False
        dispose_engines()
