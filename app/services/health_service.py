"""Centralized system health, credential validation, and notification aggregator (Milestone 10)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.database.models import ApprovalRequest, WorkflowExecution
from app.database.repositories.activity_repo import get_system_flag
from app.services.application_assistant.deadline_monitor import local_today
from app.services.backup_service import list_backups
from app.services.quota_tracker import get_provider_quota_status
from app.services.scheduler_service import get_scheduler_singleton


def collect_system_health(
    session: Session,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Collect real-time health, credential, quota, backup, and notification status."""
    cfg = settings or get_settings()

    # 1. Database connectivity
    db_ok = False
    try:
        session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    # 2. Scheduler & Pause state
    sched = get_scheduler_singleton(cfg)
    paused = get_system_flag(session, "system_paused", "false").lower() == "true"

    # 3. Credential configuration status (never exposes raw secrets)
    safe = cfg.safe_summary()
    creds = {
        "tavily_configured": bool(cfg.tavily_api_key),
        "nvidia_configured": bool(cfg.nvidia_api_key),
        "gmail_oauth_client_configured": bool(safe.get("gmail_credentials_configured")),
        "gmail_token_configured": bool(safe.get("gmail_token_configured")),
        "dashboard_auth_enabled": bool(cfg.dashboard_auth_enabled and cfg.dashboard_password_hash),
    }

    # 4. Quotas & Backups
    tavily_q = get_provider_quota_status(session, "tavily", settings=cfg)
    nvidia_q = get_provider_quota_status(session, "nvidia", settings=cfg)
    backups = list_backups(settings=cfg)

    # 5. Notifications
    notifications: list[dict[str, str]] = []
    failed_wfs = list(
        session.scalars(
            select(WorkflowExecution).where(WorkflowExecution.status == "failed")
        ).all()
    )
    if failed_wfs:
        notifications.append(
            {
                "level": "error",
                "message": f"{len(failed_wfs)} workflow execution(s) failed and need review.",
            }
        )

    pending_aprs = list(
        session.scalars(
            select(ApprovalRequest).where(ApprovalRequest.status == "pending")
        ).all()
    )
    if pending_aprs:
        notifications.append(
            {
                "level": "warning",
                "message": f"{len(pending_aprs)} pending approval request(s) awaiting your decision.",
            }
        )

    for q in (tavily_q, nvidia_q):
        if q["limit_reached"]:
            notifications.append(
                {
                    "level": "error",
                    "message": f"{q['provider'].upper()} quota limit reached ({q['used']}/{q['limit']}).",
                }
            )
        elif q["approaching_limit"]:
            notifications.append(
                {
                    "level": "warning",
                    "message": f"{q['provider'].upper()} quota at {q['pct']}% ({q['used']}/{q['limit']}).",
                }
            )

    if not backups and cfg.is_sqlite:
        notifications.append(
            {
                "level": "info",
                "message": "No local SQLite backup created yet. Create a verified backup in Settings -> Backups.",
            }
        )

    return {
        "database_ok": db_ok,
        "database_backend": safe["database_backend"],
        "system_paused": paused,
        "scheduler_running": sched.is_running,
        "scheduler_paused": sched.is_paused,
        "credentials": creds,
        "quotas": {"tavily": tavily_q, "nvidia": nvidia_q},
        "backup_count": len(backups),
        "latest_backup": backups[0].name if backups else None,
        "notifications": notifications,
        "checked_date": local_today(cfg.app_timezone).isoformat(),
    }
