"""Repository for persisting, deduplicating, searching, and updating Opportunity records."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session

from app.database.models import APPLICATION_STATUSES, Opportunity
from app.services.discovery.deduplication import is_probable_duplicate
from app.services.discovery.schemas import ProcessedOpportunity


def find_existing_duplicate(
    session: Session,
    *,
    dedup_key: str,
    company_name: str,
    position: str,
    url: str,
) -> Opportunity | None:
    """Check for exact dedup_key match or probable duplicate URL/title at the same company."""
    exact = session.scalar(select(Opportunity).where(Opportunity.dedup_key == dedup_key))
    if exact is not None:
        return exact

    # Check existing records at the same company (or same URL) for near-duplicates.
    same_company_rows = list(
        session.scalars(
            select(Opportunity).where(Opportunity.company_name.ilike(company_name.strip()))
        ).all()
    )
    for row in same_company_rows:
        if is_probable_duplicate(
            company_a=company_name,
            position_a=position,
            url_a=url,
            company_b=row.company_name,
            position_b=row.position,
            url_b=row.official_apply_url or row.source_url,
        ):
            return row
    return None


def save_discovered_opportunity(session: Session, item: ProcessedOpportunity) -> Opportunity:
    """Insert a newly discovered opportunity into the database."""
    record = Opportunity(
        dedup_key=item.dedup_key,
        company_name=item.company_name,
        position=item.position,
        description=item.description,
        official_apply_url=item.official_apply_url,
        source_url=item.source_url,
        discovered_at=item.discovered_at,
        deadline=item.deadline,
        duration=item.duration,
        stipend=item.stipend,
        is_paid=item.is_paid,
        location=item.location,
        work_mode=item.work_mode,
        eligibility_text=item.eligibility_text,
        eligibility_status=item.eligibility_status,
        required_skills=item.required_skills,
        relevance_score=item.relevance_score,
        score_breakdown=item.score_breakdown,
        verification_status=item.verification_status,
        application_status="Discovered",
        uncertainty_notes=item.uncertainty_notes,
    )
    session.add(record)
    session.flush()
    return record


def list_opportunities(
    session: Session,
    *,
    search: str | None = None,
    verification_status: str | None = None,
    eligibility_status: str | None = None,
    application_status: str | None = None,
    work_mode: str | None = None,
    paid_only: bool = False,
    min_score: float = 0.0,
    sort_by: Literal["score_desc", "deadline_asc", "newest"] = "score_desc",
    limit: int = 100,
    offset: int = 0,
) -> list[Opportunity]:
    """Query opportunities with filtering, sorting, and pagination."""
    stmt = select(Opportunity)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            Opportunity.company_name.ilike(pattern)
            | Opportunity.position.ilike(pattern)
            | Opportunity.description.ilike(pattern)
            | Opportunity.location.ilike(pattern)
        )
    if verification_status and verification_status != "All":
        stmt = stmt.where(Opportunity.verification_status == verification_status)
    if eligibility_status and eligibility_status != "All":
        stmt = stmt.where(Opportunity.eligibility_status == eligibility_status)
    if application_status and application_status != "All":
        stmt = stmt.where(Opportunity.application_status == application_status)
    if work_mode and work_mode != "All":
        stmt = stmt.where(Opportunity.work_mode == work_mode)
    if paid_only:
        stmt = stmt.where(Opportunity.is_paid.is_(True))
    if min_score > 0:
        stmt = stmt.where(Opportunity.relevance_score >= min_score)

    if sort_by == "deadline_asc":
        stmt = stmt.order_by(Opportunity.deadline.is_(None), asc(Opportunity.deadline))
    elif sort_by == "newest":
        stmt = stmt.order_by(desc(Opportunity.discovered_at))
    else:
        stmt = stmt.order_by(desc(Opportunity.relevance_score), desc(Opportunity.discovered_at))

    stmt = stmt.limit(limit).offset(offset)
    return list(session.scalars(stmt).all())


def update_opportunity_status(
    session: Session,
    opportunity_id: str,
    new_status: str,
) -> Opportunity | None:
    """Update an opportunity's tracked application status safely."""
    if new_status not in APPLICATION_STATUSES:
        raise ValueError(f"Unsupported application status: {new_status}")
    row = session.get(Opportunity, opportunity_id)
    if row is None:
        return None
    row.application_status = new_status
    session.flush()
    return row


def delete_opportunity(session: Session, opportunity_id: str) -> bool:
    """Remove a single opportunity (useful for clearing mock test entries)."""
    row = session.get(Opportunity, opportunity_id)
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True
