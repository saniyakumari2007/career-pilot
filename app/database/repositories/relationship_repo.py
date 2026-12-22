"""Repository for many-to-many RecruiterOpportunityLink persistence and queries."""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.models import (
    RELATIONSHIP_CONFIDENCE_LEVELS,
    RELATIONSHIP_TYPES,
    VERIFICATION_STATUSES,
    Company,
    Opportunity,
    Recruiter,
    RecruiterOpportunityLink,
)
from app.utils.security import compute_dedup_key, is_safe_http_url


def build_relationship_dedup_key(recruiter_id: str, opportunity_id: str) -> str:
    """Compute deterministic SHA-256 deduplication key for a recruiter-opportunity pair."""
    return compute_dedup_key("rol", recruiter_id.strip(), opportunity_id.strip())


def _validate_score(score: float) -> float:
    val = float(score)
    if math.isnan(val) or math.isinf(val) or val < 0.0 or val > 100.0:
        raise ValueError(f"match_score must be between 0 and 100 (got {score}).")
    return round(val, 2)


def _validate_link_inputs(
    session: Session,
    *,
    recruiter_id: str,
    opportunity_id: str,
    company_id: str | None,
    relationship_type: str,
    confidence_level: str,
    verification_status: str,
    match_score: float,
    source_urls: list[str] | None,
) -> tuple[float, list[str]]:
    if relationship_type not in RELATIONSHIP_TYPES:
        raise ValueError(
            f"Invalid relationship_type '{relationship_type}'. Allowed: {', '.join(RELATIONSHIP_TYPES)}."
        )
    if confidence_level not in RELATIONSHIP_CONFIDENCE_LEVELS:
        raise ValueError(
            f"Invalid confidence_level '{confidence_level}'. Allowed: {', '.join(RELATIONSHIP_CONFIDENCE_LEVELS)}."
        )
    if verification_status not in VERIFICATION_STATUSES:
        raise ValueError(
            f"Invalid verification_status '{verification_status}'. Allowed: {', '.join(VERIFICATION_STATUSES)}."
        )

    rec = session.get(Recruiter, recruiter_id)
    if rec is None:
        raise ValueError(f"Referenced recruiter_id does not exist: {recruiter_id}")
    opp = session.get(Opportunity, opportunity_id)
    if opp is None:
        raise ValueError(f"Referenced opportunity_id does not exist: {opportunity_id}")
    if company_id is not None and session.get(Company, company_id) is None:
        raise ValueError(f"Referenced company_id does not exist: {company_id}")

    # Enforce same-company consistency — never permit cross-company links
    if rec.company_id and opp.company_id and rec.company_id != opp.company_id:
        raise ValueError(
            f"Cross-company relationship rejected: recruiter company '{rec.company_id}' != opportunity company '{opp.company_id}'."
        )
    if company_id is not None:
        if rec.company_id and rec.company_id != company_id:
            raise ValueError(
                f"Cross-company relationship rejected: recruiter belongs to '{rec.company_id}', not '{company_id}'."
            )
        if opp.company_id and opp.company_id != company_id:
            raise ValueError(
                f"Cross-company relationship rejected: opportunity belongs to '{opp.company_id}', not '{company_id}'."
            )

    clean_score = _validate_score(match_score)
    clean_urls: list[str] = []
    for raw in source_urls or []:
        u = str(raw).strip()
        if not u:
            continue
        if not is_safe_http_url(u):
            raise ValueError(f"Invalid HTTP/HTTPS URL in source_urls: {u}")
        if u not in clean_urls:
            clean_urls.append(u)

    return clean_score, clean_urls


def get_link_by_pair(
    session: Session, recruiter_id: str, opportunity_id: str
) -> RecruiterOpportunityLink | None:
    dk = build_relationship_dedup_key(recruiter_id, opportunity_id)
    return session.scalar(
        select(RecruiterOpportunityLink).where(RecruiterOpportunityLink.dedup_key == dk)
    )


def upsert_relationship_link(
    session: Session,
    *,
    recruiter_id: str,
    opportunity_id: str,
    company_id: str | None = None,
    relationship_type: str = "needs_verification",
    confidence_level: str = "low",
    match_score: float = 0.0,
    verification_status: str = "needs_verification",
    evidence_summary: str = "",
    source_urls: list[str] | None = None,
    is_confirmed: bool = False,
    force_overwrite: bool = False,
) -> tuple[RecruiterOpportunityLink, bool]:
    """Create or update a recruiter-opportunity link atomically.

    Returns `(link, created_bool)`.
    """
    clean_score, clean_urls = _validate_link_inputs(
        session,
        recruiter_id=recruiter_id,
        opportunity_id=opportunity_id,
        company_id=company_id,
        relationship_type=relationship_type,
        confidence_level=confidence_level,
        verification_status=verification_status,
        match_score=match_score,
        source_urls=source_urls,
    )
    dk = build_relationship_dedup_key(recruiter_id, opportunity_id)
    existing = get_link_by_pair(session, recruiter_id, opportunity_id)

    if existing is None:
        link = RecruiterOpportunityLink(
            dedup_key=dk,
            company_id=company_id,
            recruiter_id=recruiter_id,
            opportunity_id=opportunity_id,
            relationship_type=relationship_type,
            confidence_level=confidence_level,
            match_score=clean_score,
            verification_status=verification_status,
            evidence_summary=evidence_summary,
            source_urls=clean_urls,
            is_confirmed=bool(is_confirmed),
        )
        session.add(link)
        session.flush()
        return link, True

    # Preserve existing confirmed/verified associations unless new evidence confirms or forced
    if not force_overwrite and existing.is_confirmed and not is_confirmed:
        return existing, False

    existing.company_id = company_id
    existing.relationship_type = relationship_type
    existing.confidence_level = confidence_level
    existing.match_score = clean_score
    existing.verification_status = verification_status
    existing.evidence_summary = evidence_summary
    existing.source_urls = clean_urls
    existing.is_confirmed = bool(is_confirmed)
    session.flush()
    return existing, False


def cleanup_orphaned_company_links(session: Session) -> int:
    """Remove relationship links whose company was deleted (`company_id IS NULL`)."""
    orphans = list(
        session.scalars(
            select(RecruiterOpportunityLink).where(RecruiterOpportunityLink.company_id.is_(None))
        ).all()
    )
    for row in orphans:
        session.delete(row)
    if orphans:
        session.flush()
    return len(orphans)


def list_links_for_opportunity(
    session: Session,
    opportunity_id: str,
    *,
    relationship_type: str | None = None,
    confidence_level: str | None = None,
    min_match_score: float = 0.0,
    limit: int = 50,
    offset: int = 0,
) -> list[RecruiterOpportunityLink]:
    stmt = select(RecruiterOpportunityLink).where(
        RecruiterOpportunityLink.opportunity_id == opportunity_id
    )
    if relationship_type and relationship_type != "All":
        stmt = stmt.where(RecruiterOpportunityLink.relationship_type == relationship_type)
    if confidence_level and confidence_level != "All":
        stmt = stmt.where(RecruiterOpportunityLink.confidence_level == confidence_level)
    if min_match_score > 0:
        stmt = stmt.where(RecruiterOpportunityLink.match_score >= float(min_match_score))
    stmt = (
        stmt.order_by(desc(RecruiterOpportunityLink.match_score))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def list_links_for_recruiter(
    session: Session,
    recruiter_id: str,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[RecruiterOpportunityLink]:
    stmt = (
        select(RecruiterOpportunityLink)
        .where(RecruiterOpportunityLink.recruiter_id == recruiter_id)
        .order_by(desc(RecruiterOpportunityLink.match_score))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def list_links_for_company(
    session: Session,
    company_id: str,
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[RecruiterOpportunityLink]:
    stmt = (
        select(RecruiterOpportunityLink)
        .where(RecruiterOpportunityLink.company_id == company_id)
        .order_by(desc(RecruiterOpportunityLink.match_score))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())
