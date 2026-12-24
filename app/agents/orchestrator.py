"""Career Manager orchestration interface & pause state helper (Milestone 9)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.database.repositories.activity_repo import get_system_flag


def is_system_paused(session: Session) -> bool:
    """Return True when the user has paused autonomous execution."""
    return get_system_flag(session, "system_paused", default="false").lower() == "true"


__all__ = ["is_system_paused"]
