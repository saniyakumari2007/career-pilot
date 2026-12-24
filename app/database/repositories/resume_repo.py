"""Repository for persistent ResumeVersion and ResumeAnalysisHistory records."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.models import ResumeAnalysisHistory, ResumeVersion


def create_resume_version(
    session: Session,
    *,
    version_label: str,
    source_file_path: str = "",
    extracted_text: str = "",
    extracted_skills: list[str] | None = None,
    extracted_projects: list[str] | None = None,
    extracted_certifications: list[str] | None = None,
    extracted_achievements: list[str] | None = None,
    extracted_sections: dict[str, str] | None = None,
    page_count: int = 0,
    parse_status: str = "pending",
    parse_warnings: list[str] | None = None,
    target_opportunity_id: str | None = None,
    is_base: bool = False,
    set_active: bool = False,
) -> ResumeVersion:
    """Create a new ResumeVersion record and optionally set it active."""
    if not version_label.strip():
        raise ValueError("version_label is required.")

    if set_active:
        for existing in session.scalars(select(ResumeVersion).where(ResumeVersion.is_active.is_(True))).all():
            existing.is_active = False

    row = ResumeVersion(
        version_label=version_label.strip(),
        target_opportunity_id=target_opportunity_id,
        source_file_path=source_file_path,
        extracted_text=extracted_text,
        extracted_skills=list(extracted_skills or []),
        extracted_projects=list(extracted_projects or []),
        extracted_certifications=list(extracted_certifications or []),
        extracted_achievements=list(extracted_achievements or []),
        extracted_sections=dict(extracted_sections or {}),
        page_count=page_count,
        parse_status=parse_status,
        parse_warnings=list(parse_warnings or []),
        is_base=is_base,
        is_active=set_active,
        is_archived=False,
        approval_status="pending",
    )
    session.add(row)
    session.flush()
    return row


def get_resume_by_id(session: Session, resume_id: str) -> ResumeVersion | None:
    return session.get(ResumeVersion, resume_id)


def get_active_resume(session: Session) -> ResumeVersion | None:
    active = session.scalar(
        select(ResumeVersion).where(
            ResumeVersion.is_active.is_(True),
            ResumeVersion.is_archived.is_(False),
        )
    )
    if active is not None:
        return active
    return session.scalar(
        select(ResumeVersion)
        .where(ResumeVersion.is_archived.is_(False))
        .order_by(desc(ResumeVersion.is_base), desc(ResumeVersion.updated_at))
    )


def list_resume_versions(
    session: Session,
    *,
    include_archived: bool = False,
    limit: int = 100,
) -> list[ResumeVersion]:
    stmt = select(ResumeVersion).order_by(desc(ResumeVersion.is_active), desc(ResumeVersion.updated_at))
    if not include_archived:
        stmt = stmt.where(ResumeVersion.is_archived.is_(False))
    return list(session.scalars(stmt.limit(limit)).all())


def set_active_resume(session: Session, resume_id: str) -> ResumeVersion:
    target = get_resume_by_id(session, resume_id)
    if target is None:
        raise ValueError(f"ResumeVersion '{resume_id}' not found.")
    if target.is_archived:
        raise ValueError("Cannot activate an archived resume version.")

    for row in session.scalars(select(ResumeVersion).where(ResumeVersion.is_active.is_(True))).all():
        row.is_active = False
    target.is_active = True
    session.flush()
    return target


def deactivate_resume_version(session: Session, resume_id: str) -> ResumeVersion:
    """Deactivate/archive an outdated resume version without deleting its history."""
    target = get_resume_by_id(session, resume_id)
    if target is None:
        raise ValueError(f"ResumeVersion '{resume_id}' not found.")
    target.is_active = False
    target.is_archived = True
    session.flush()
    return target


def approve_resume_version(session: Session, resume_id: str) -> ResumeVersion:
    target = get_resume_by_id(session, resume_id)
    if target is None:
        raise ValueError(f"ResumeVersion '{resume_id}' not found.")
    target.approval_status = "approved"
    session.flush()
    return target


def update_resume_extracted_data(
    session: Session,
    resume_id: str,
    *,
    extracted_text: str | None = None,
    extracted_skills: list[str] | None = None,
    extracted_projects: list[str] | None = None,
    extracted_certifications: list[str] | None = None,
    extracted_achievements: list[str] | None = None,
    extracted_sections: dict[str, str] | None = None,
) -> ResumeVersion:
    """Allow manual correction of extracted resume text and structured sections."""
    target = get_resume_by_id(session, resume_id)
    if target is None:
        raise ValueError(f"ResumeVersion '{resume_id}' not found.")

    if extracted_text is not None:
        target.extracted_text = extracted_text
    if extracted_skills is not None:
        target.extracted_skills = list(dict.fromkeys(s.strip() for s in extracted_skills if s and s.strip()))
    if extracted_projects is not None:
        target.extracted_projects = [p.strip() for p in extracted_projects if p and p.strip()]
    if extracted_certifications is not None:
        target.extracted_certifications = [c.strip() for c in extracted_certifications if c and c.strip()]
    if extracted_achievements is not None:
        target.extracted_achievements = [a.strip() for a in extracted_achievements if a and a.strip()]
    if extracted_sections is not None:
        target.extracted_sections = dict(extracted_sections)
    if target.parse_status in ("scanned_or_empty", "failed", "pending") and (target.extracted_text or "").strip():
        target.parse_status = "manual"
    session.flush()
    return target


def record_resume_analysis(
    session: Session,
    *,
    resume_version_id: str,
    analysis_type: str,
    score: float | None = None,
    summary: str = "",
    details: dict[str, Any] | None = None,
    opportunity_id: str | None = None,
    application_id: str | None = None,
) -> ResumeAnalysisHistory:
    """Append an immutable historical assessment record."""
    entry = ResumeAnalysisHistory(
        resume_version_id=resume_version_id,
        opportunity_id=opportunity_id,
        application_id=application_id,
        analysis_type=analysis_type,
        score=score,
        summary=summary,
        details=dict(details or {}),
    )
    session.add(entry)
    session.flush()
    return entry


def list_resume_analyses(
    session: Session,
    *,
    resume_version_id: str | None = None,
    application_id: str | None = None,
    analysis_type: str | None = None,
    limit: int = 100,
) -> list[ResumeAnalysisHistory]:
    stmt = select(ResumeAnalysisHistory).order_by(desc(ResumeAnalysisHistory.created_at))
    if resume_version_id:
        stmt = stmt.where(ResumeAnalysisHistory.resume_version_id == resume_version_id)
    if application_id:
        stmt = stmt.where(ResumeAnalysisHistory.application_id == application_id)
    if analysis_type:
        stmt = stmt.where(ResumeAnalysisHistory.analysis_type == analysis_type)
    return list(session.scalars(stmt.limit(limit)).all())
