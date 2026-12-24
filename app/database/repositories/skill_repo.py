"""Repository for Skill inventory, evidence classification, and learning progress."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.models import Skill

VALID_EVIDENCE_STATUSES: tuple[str, ...] = (
    "demonstrated",
    "listed_not_demonstrated",
    "partially_aligned",
    "missing",
    "needs_verification",
)

VALID_LEARNING_STATUSES: tuple[str, ...] = (
    "not_started",
    "learning",
    "practiced",
    "demonstrated",
    "needs_review",
)


def upsert_skill(
    session: Session,
    *,
    name: str,
    category: str = "Technical",
    user_has_skill: bool = False,
    proficiency_level: str = "unknown",
    demand_count: int = 0,
    priority: str = "medium",
    priority_score: float = 0.0,
    evidence_status: str = "missing",
    learning_recommendation: str = "",
    roadmap_details: dict[str, Any] | None = None,
) -> Skill:
    """Create or update a Skill record by case-insensitive normalized name."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Skill name cannot be empty.")
    if evidence_status not in VALID_EVIDENCE_STATUSES:
        raise ValueError(f"Invalid evidence_status '{evidence_status}'.")

    existing = session.scalar(select(Skill).where(Skill.name.ilike(clean_name)))
    if existing is None:
        row = Skill(
            name=clean_name,
            category=category,
            user_has_skill=user_has_skill,
            proficiency_level=proficiency_level,
            demand_count=demand_count,
            priority=priority,
            priority_score=priority_score,
            evidence_status=evidence_status,
            learning_status="demonstrated" if evidence_status == "demonstrated" else "not_started",
            learning_recommendation=learning_recommendation,
            roadmap_details=dict(roadmap_details or {}),
        )
        session.add(row)
        session.flush()
        return row

    existing.category = category
    existing.demand_count = demand_count
    existing.priority = priority
    existing.priority_score = priority_score
    existing.evidence_status = evidence_status
    if user_has_skill:
        existing.user_has_skill = True
    if proficiency_level != "unknown":
        existing.proficiency_level = proficiency_level
    if learning_recommendation:
        existing.learning_recommendation = learning_recommendation
    if roadmap_details is not None:
        existing.roadmap_details = dict(roadmap_details)
    session.flush()
    return existing


def list_skills(session: Session, *, limit: int = 200) -> list[Skill]:
    stmt = select(Skill).order_by(desc(Skill.priority_score), desc(Skill.demand_count), Skill.name.asc())
    return list(session.scalars(stmt.limit(limit)).all())


def update_learning_progress(
    session: Session,
    skill_id: str,
    *,
    learning_status: str,
    evidence_notes: str = "",
) -> Skill:
    """Update user learning status; requires evidence_notes to mark a skill 'demonstrated'."""
    if learning_status not in VALID_LEARNING_STATUSES:
        raise ValueError(f"Invalid learning_status '{learning_status}'.")

    row = session.get(Skill, skill_id)
    if row is None:
        raise ValueError(f"Skill '{skill_id}' not found.")

    clean_notes = evidence_notes.strip()
    if learning_status == "demonstrated" and not (clean_notes or row.evidence_notes.strip()):
        raise ValueError(
            "Cannot mark a skill as 'demonstrated' without user-provided evidence notes or completed practical work."
        )

    row.learning_status = learning_status
    if clean_notes:
        row.evidence_notes = clean_notes
    if learning_status == "demonstrated":
        row.user_has_skill = True
        row.evidence_status = "demonstrated"
    session.flush()
    return row
