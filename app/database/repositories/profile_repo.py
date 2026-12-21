"""Repository for reading and updating the persistent UserProfile."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.config.defaults import DEFAULT_USER_PROFILE
from app.database.models import UserProfile

EDITABLE_PROFILE_FIELDS: frozenset[str] = frozenset(
    {
        "full_name",
        "degree",
        "university",
        "academic_year",
        "cgpa",
        "cgpa_note",
        "github_url",
        "linkedin_url",
        "email",
        "primary_interests",
        "flagship_project",
        "leadership_roles",
        "target_window",
        "preferred_duration",
        "location_priorities",
        "preferred_opportunity_types",
        "paid_preferred",
        "notes",
    }
)


def get_profile(session: Session, profile_id: str = "default") -> UserProfile:
    """Return the persisted user profile, seeding defaults if missing."""
    profile = session.get(UserProfile, profile_id)
    if profile is None:
        profile = UserProfile(id=profile_id, **DEFAULT_USER_PROFILE)
        session.add(profile)
        session.flush()
    return profile


def update_profile(
    session: Session,
    updates: dict[str, Any],
    profile_id: str = "default",
) -> UserProfile:
    """Apply validated partial updates to the user profile."""
    profile = get_profile(session, profile_id=profile_id)
    for key, value in updates.items():
        if key not in EDITABLE_PROFILE_FIELDS:
            continue
        setattr(profile, key, value)
    session.flush()
    return profile
