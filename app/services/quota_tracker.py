"""Free-tier API usage tracking & quota protection (Milestone 10)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.database.repositories.activity_repo import get_system_flag, set_system_flag


def _usage_key(provider: str, period: str) -> str:
    return f"api_usage:{provider.lower()}:{period}"


def _current_period(provider: str) -> str:
    now = datetime.now(timezone.utc)
    if provider.lower() == "tavily":
        return now.strftime("%Y-%m")
    return now.strftime("%Y-%m-%d")


def record_api_call(
    session: Session,
    provider: str,
    *,
    count: int = 1,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Increment API usage counter for a provider and return updated quota status."""
    period = _current_period(provider)
    key = _usage_key(provider, period)
    raw = get_system_flag(session, key, "0")
    try:
        current = int(raw)
    except ValueError:
        current = 0
    updated = current + max(1, count)
    set_system_flag(session, key, str(updated))
    return get_provider_quota_status(session, provider, settings=settings)


def get_provider_quota_status(
    session: Session,
    provider: str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    prov = provider.lower()
    period = _current_period(prov)
    key = _usage_key(prov, period)
    try:
        used = int(get_system_flag(session, key, "0"))
    except ValueError:
        used = 0

    limit = cfg.tavily_monthly_quota if prov == "tavily" else cfg.nvidia_daily_call_limit
    pct = round(100.0 * (used / max(1, limit)), 1)
    return {
        "provider": prov,
        "period": period,
        "used": used,
        "limit": limit,
        "pct": pct,
        "approaching_limit": pct >= 80.0,
        "limit_reached": used >= limit,
    }


def check_quota_allowance(
    session: Session,
    provider: str,
    *,
    settings: Settings | None = None,
) -> bool:
    """Return False if the configured free-tier limit has been reached."""
    status = get_provider_quota_status(session, provider, settings=settings)
    return not bool(status["limit_reached"])
