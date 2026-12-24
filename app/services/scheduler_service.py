"""Managed APScheduler background service for CAREER PILOT (Milestone 9).

Guarantees:
- Singleton lock prevents duplicate scheduler instances across Streamlit reruns.
- Uses Asia/Kolkata timezone and misfire_grace_time / max_instances=1.
- Persists job definitions and execution history in SQLite/PostgreSQL.
- Never sends emails, LinkedIn messages, or submits applications automatically.
"""

from __future__ import annotations

import threading
import time
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from app.agents.langgraph_manager import CareerManagerGraph, WorkflowType
from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.repositories.workflow_repo import (
    list_scheduler_jobs,
    record_scheduler_run,
    upsert_scheduler_job,
)
from app.database.session import session_scope
from app.logging_system.activity_logger import ActivityLogger

DEFAULT_SCHEDULED_JOBS: tuple[tuple[str, str, WorkflowType, str], ...] = (
    ("job_daily_discovery", "Internship Discovery", "daily", "0 8 * * *"),
    ("job_daily_company_intel", "Company Intelligence", "company_recruiter", "30 8 * * *"),
    ("job_daily_deadlines", "Application Deadline Monitoring", "application_prep", "0 9 * * *"),
    ("job_daily_interview", "Interview Preparation Review", "interview_prep", "0 18 * * *"),
    ("job_weekly_resume_skill", "Resume & Skill Reassessment", "resume_skill", "0 10 * * sun"),
    ("job_weekly_career_report", "Weekly Career Report", "weekly", "0 19 * * sun"),
    ("job_monthly_market_intel", "Monthly Market Intelligence Report", "monthly", "0 20 1 * *"),
)

_LOCK = threading.Lock()
_SCHEDULER_INSTANCE: CareerPilotScheduler | None = None


class CareerPilotScheduler:
    """Thread-safe singleton wrapper around APScheduler BackgroundScheduler."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.tz = ZoneInfo(self.settings.app_timezone)
        self._scheduler = BackgroundScheduler(
            timezone=self.tz,
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": 3600,
            },
        )
        self._paused = False

    @property
    def is_running(self) -> bool:
        return bool(self._scheduler.running)

    @property
    def is_paused(self) -> bool:
        return self._paused

    def sync_job_definitions(self, session: Session) -> None:
        """Persist default scheduled job metadata into `scheduler_jobs`."""
        for job_id, job_name, wf_type, cron_expr in DEFAULT_SCHEDULED_JOBS:
            upsert_scheduler_job(
                session,
                job_id=job_id,
                job_name=job_name,
                workflow_type=wf_type,
                schedule_spec=cron_expr,
                enabled=True,
            )

    def _execute_job(self, job_id: str, workflow_type: WorkflowType) -> None:
        t0 = time.monotonic()
        with session_scope(self.settings.database_url) as session:
            if self._paused or is_system_paused(session):
                record_scheduler_run(
                    session,
                    job_id=job_id,
                    status="skipped_paused",
                )
                return
            try:
                wf = CareerManagerGraph(session, settings=self.settings).run_workflow(
                    workflow_type=workflow_type,
                    mode="live" if (self.settings.tavily_api_key and self.settings.nvidia_api_key) else "mock",
                )
                elapsed = int((time.monotonic() - t0) * 1000)
                record_scheduler_run(
                    session,
                    job_id=job_id,
                    workflow_execution_id=wf.id,
                    status=wf.status,
                    duration_ms=elapsed,
                )
            except Exception as exc:
                elapsed = int((time.monotonic() - t0) * 1000)
                record_scheduler_run(
                    session,
                    job_id=job_id,
                    status="failed",
                    duration_ms=elapsed,
                    error_details=f"{type(exc).__name__}: {exc}",
                )

    def start(self) -> bool:
        """Start the scheduler idempotently (returns False if already running or disabled)."""
        if not self.settings.scheduler_enabled:
            return False
        if self._scheduler.running:
            return False

        with session_scope(self.settings.database_url) as session:
            self.sync_job_definitions(session)
            db_jobs = {j.job_id: j for j in list_scheduler_jobs(session)}

        for job_id, job_name, wf_type, cron_expr in DEFAULT_SCHEDULED_JOBS:
            db_cfg = db_jobs.get(job_id)
            if db_cfg and not db_cfg.enabled:
                continue
            parts = cron_expr.split()
            trigger = CronTrigger(
                minute=parts[0],
                hour=parts[1],
                day=parts[2],
                month=parts[3],
                day_of_week=parts[4],
                timezone=self.tz,
            )
            self._scheduler.add_job(
                self._execute_job,
                trigger=trigger,
                id=job_id,
                name=job_name,
                args=[job_id, wf_type],
                replace_existing=True,
            )

        self._scheduler.start()
        with session_scope(self.settings.database_url) as session:
            for j in self._scheduler.get_jobs():
                upsert_scheduler_job(
                    session,
                    job_id=j.id,
                    job_name=j.name,
                    workflow_type=j.args[1],
                    schedule_spec=str(j.trigger),
                    next_run_at=j.next_run_time,
                )
            ActivityLogger().log_action(
                session,
                agent_name="scheduler",
                task_description="Started APScheduler background service",
                execution_status="success",
                output_summary=f"jobs={len(self._scheduler.get_jobs())}, tz={self.settings.app_timezone}",
            )
        return True

    def pause(self) -> None:
        self._paused = True
        if self._scheduler.running:
            self._scheduler.pause()

    def resume(self) -> None:
        self._paused = False
        if self._scheduler.running:
            self._scheduler.resume()

    def stop(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            with session_scope(self.settings.database_url) as session:
                ActivityLogger().log_action(
                    session,
                    agent_name="scheduler",
                    task_description="Stopped APScheduler background service",
                    execution_status="success",
                )

    def status(self) -> dict[str, Any]:
        jobs = self._scheduler.get_jobs() if self._scheduler.running else []
        return {
            "running": self.is_running,
            "paused": self.is_paused,
            "timezone": str(self.tz),
            "registered_jobs": len(jobs),
            "jobs": [
                {
                    "id": j.id,
                    "name": j.name,
                    "next_run_time": j.next_run_time.isoformat() if j.next_run_time else None,
                }
                for j in jobs
            ],
        }


def get_scheduler_singleton(settings: Settings | None = None) -> CareerPilotScheduler:
    """Return the process-wide singleton scheduler (prevents duplicate startup)."""
    global _SCHEDULER_INSTANCE
    with _LOCK:
        if _SCHEDULER_INSTANCE is None:
            _SCHEDULER_INSTANCE = CareerPilotScheduler(settings=settings)
        return _SCHEDULER_INSTANCE
