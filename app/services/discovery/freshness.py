"""Opportunity freshness and deadline expiry detection."""

from __future__ import annotations

from datetime import date, datetime, timezone

from app.services.discovery.schemas import FreshnessAssessment


def assess_freshness(
    *,
    deadline: date | None,
    last_checked_at: datetime | None,
    today: date | None = None,
    stale_after_days: int = 14,
    expiring_soon_days: int = 7,
) -> FreshnessAssessment:
    """Classify an opportunity's deadline expiry and verification freshness."""
    ref_today = today or datetime.now(timezone.utc).date()

    days_since_checked = 0
    if last_checked_at is not None:
        checked_date = (
            last_checked_at.astimezone(timezone.utc).date()
            if last_checked_at.tzinfo is not None
            else last_checked_at.date()
        )
        days_since_checked = max(0, (ref_today - checked_date).days)

    is_stale = days_since_checked > stale_after_days

    if deadline is not None:
        days_left = (deadline - ref_today).days
        if days_left < 0:
            return FreshnessAssessment(
                status="expired",
                days_until_deadline=days_left,
                days_since_checked=days_since_checked,
                is_expired=True,
                is_stale=is_stale,
                note=f"Deadline passed {abs(days_left)} day(s) ago ({deadline.isoformat()}).",
            )
        if days_left <= expiring_soon_days:
            return FreshnessAssessment(
                status="expiring_soon",
                days_until_deadline=days_left,
                days_since_checked=days_since_checked,
                is_expired=False,
                is_stale=is_stale,
                note=f"Deadline in {days_left} day(s) ({deadline.isoformat()}).",
            )
        if is_stale:
            return FreshnessAssessment(
                status="stale",
                days_until_deadline=days_left,
                days_since_checked=days_since_checked,
                is_expired=False,
                is_stale=True,
                note=f"Not re-verified in {days_since_checked} days.",
            )
        return FreshnessAssessment(
            status="active",
            days_until_deadline=days_left,
            days_since_checked=days_since_checked,
            is_expired=False,
            is_stale=False,
            note=f"Open ({days_left} day(s) until {deadline.isoformat()}).",
        )

    if is_stale:
        return FreshnessAssessment(
            status="stale",
            days_until_deadline=None,
            days_since_checked=days_since_checked,
            is_expired=False,
            is_stale=True,
            note=f"No deadline listed; last checked {days_since_checked} days ago.",
        )

    return FreshnessAssessment(
        status="unknown_deadline",
        days_until_deadline=None,
        days_since_checked=days_since_checked,
        is_expired=False,
        is_stale=False,
        note="Deadline not specified in source; verify on official page.",
    )
