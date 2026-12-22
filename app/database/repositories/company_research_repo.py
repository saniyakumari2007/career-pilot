"""Repository for auditable CompanyResearchHistory snapshots."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    RESEARCH_STATUSES,
    VERIFICATION_STATUSES,
    Company,
    CompanyResearchHistory,
)
from app.utils.security import is_safe_http_url


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return utc_now()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def save_research_history(
    session: Session,
    *,
    company_id: str | None,
    research_run_id: str = "",
    research_type: str = "company_profile",
    research_status: str = "completed",
    source_urls: list[str] | None = None,
    findings_summary: str = "",
    verification_status: str = "needs_verification",
    researched_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> CompanyResearchHistory:
    """Persist an auditable company research history entry."""
    if research_status not in RESEARCH_STATUSES:
        raise ValueError(
            f"Invalid research_status '{research_status}'. Allowed: {', '.join(RESEARCH_STATUSES)}."
        )
    if verification_status not in VERIFICATION_STATUSES:
        raise ValueError(
            f"Invalid verification_status '{verification_status}'. Allowed: {', '.join(VERIFICATION_STATUSES)}."
        )
    if company_id is not None and session.get(Company, company_id) is None:
        raise ValueError(f"Referenced company_id does not exist: {company_id}")

    validated_urls: list[str] = []
    for raw_url in source_urls or []:
        cleaned = str(raw_url).strip()
        if not cleaned:
            continue
        if not is_safe_http_url(cleaned):
            raise ValueError(f"Invalid HTTP/HTTPS URL in source_urls: {cleaned}")
        validated_urls.append(cleaned)

    entry = CompanyResearchHistory(
        company_id=company_id,
        research_run_id=research_run_id.strip(),
        research_type=research_type.strip() or "company_profile",
        research_status=research_status,
        source_urls=validated_urls,
        findings_summary=findings_summary,
        verification_status=verification_status,
        researched_at=_ensure_utc(researched_at),
        research_metadata=dict(metadata or {}),
    )
    session.add(entry)
    session.flush()
    return entry


def get_history_by_company(
    session: Session,
    company_id: str,
    *,
    research_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[CompanyResearchHistory]:
    stmt = select(CompanyResearchHistory).where(
        CompanyResearchHistory.company_id == company_id
    )
    if research_status and research_status != "All":
        stmt = stmt.where(CompanyResearchHistory.research_status == research_status)
    stmt = (
        stmt.order_by(desc(CompanyResearchHistory.researched_at), desc(CompanyResearchHistory.created_at))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def get_history_by_run(
    session: Session,
    research_run_id: str,
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[CompanyResearchHistory]:
    stmt = (
        select(CompanyResearchHistory)
        .where(CompanyResearchHistory.research_run_id == research_run_id)
        .order_by(desc(CompanyResearchHistory.researched_at))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def list_recent_research(
    session: Session,
    *,
    research_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[CompanyResearchHistory]:
    stmt = select(CompanyResearchHistory)
    if research_status and research_status != "All":
        stmt = stmt.where(CompanyResearchHistory.research_status == research_status)
    stmt = (
        stmt.order_by(desc(CompanyResearchHistory.researched_at), desc(CompanyResearchHistory.created_at))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def get_latest_successful_research(
    session: Session,
    company_id: str,
) -> CompanyResearchHistory | None:
    stmt = (
        select(CompanyResearchHistory)
        .where(
            CompanyResearchHistory.company_id == company_id,
            CompanyResearchHistory.research_status == "completed",
        )
        .order_by(desc(CompanyResearchHistory.researched_at), desc(CompanyResearchHistory.created_at))
        .limit(1)
    )
    return session.scalar(stmt)
