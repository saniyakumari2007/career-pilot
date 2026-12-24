"""Application Deadline Monitor using Asia/Kolkata timezone and deduplicated reminders."""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.database.repositories.application_repo import (
    list_applications,
    transition_application_status,
    update_application_fields,
)
from app.services.application_assistant.schemas import DeadlineAlert, DeadlineMonitorResult

_NON_EXPIRING_STATUSES: frozenset[str] = frozenset(
    {"Submitted", "Assessment", "Interview", "Offer", "Selected", "Rejected", "Withdrawn", "Expired"}
)


def parse_reminder_offsets(raw: str) -> list[int]:
    offsets: list[int] = []
    for part in (raw or "7,3,1,0").split(","):
        part = part.strip()
        if part.isdigit():
            offsets.append(int(part))
    return sorted(set(offsets), reverse=True) or [7, 3, 1, 0]


def local_today(tz_name: str = "Asia/Kolkata", now_utc: datetime | None = None) -> date:
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    ref = now_utc or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    return ref.astimezone(tz).date()


def monitor_application_deadlines(
    session: Session,
    *,
    settings: Settings | None = None,
    now_utc: datetime | None = None,
    mark_expired: bool = True,
) -> DeadlineMonitorResult:
    """Scan applications for approaching deadlines, expirations, and missing deadlines."""
    cfg = settings or get_settings()
    today = local_today(cfg.app_timezone, now_utc=now_utc)
    offsets = parse_reminder_offsets(cfg.application_reminder_days)

    apps = list_applications(session, limit=500)
    approaching: list[DeadlineAlert] = []
    expired_ids: list[str] = []
    missing_ids: list[str] = []

    for app_row in apps:
        if app_row.status in _NON_EXPIRING_STATUSES:
            continue

        if app_row.deadline is None:
            missing_ids.append(app_row.id)
            continue

        days_left = (app_row.deadline - today).days

        if days_left < 0:
            if mark_expired:
                transition_application_status(
                    session,
                    app_row.id,
                    "Expired",
                    changed_by="deadline_monitor",
                    reason=f"Deadline {app_row.deadline.isoformat()} passed ({abs(days_left)} day(s) ago in {cfg.app_timezone}).",
                )
            expired_ids.append(app_row.id)
            continue

        # Find the tightest matching reminder offset that hasn't been sent yet
        sent_offsets = set(int(x) for x in (app_row.reminder_sent_offsets or []))
        matching = [off for off in sorted(offsets) if days_left <= off]
        if matching:
            target_offset = matching[0]
            if target_offset not in sent_offsets:
                updated_offsets = sorted(sent_offsets | {target_offset}, reverse=True)
                update_application_fields(
                    session,
                    app_row.id,
                    reminder_sent_offsets=updated_offsets,
                )
                approaching.append(
                    DeadlineAlert(
                        application_id=app_row.id,
                        company_name=app_row.company_name,
                        position=app_row.position,
                        deadline=app_row.deadline,
                        days_remaining=days_left,
                        alert_type="reminder",
                        offset_days=target_offset,
                        message=(
                            f"{app_row.company_name} — {app_row.position}: deadline {app_row.deadline.isoformat()} "
                            f"is in {days_left} day(s) (<= {target_offset}d reminder)."
                        ),
                    )
                )

    return DeadlineMonitorResult(
        checked_count=len(apps),
        approaching_alerts=approaching,
        expired_updated=expired_ids,
        missing_deadlines=missing_ids,
    )
