"""Repository for publicly discoverable Recruiter & professional contact records."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    RECRUITER_CONTACT_STATUSES,
    VERIFICATION_STATUSES,
    Company,
    Opportunity,
    Recruiter,
)
from app.utils.security import compute_dedup_key, is_safe_http_url, normalize_url

EDITABLE_RECRUITER_FIELDS: frozenset[str] = frozenset(
    {
        "company_id",
        "opportunity_id",
        "name",
        "role",
        "company_name",
        "public_profile_url",
        "public_email",
        "relevance_note",
        "contact_status",
        "source_note",
        "source_url",
        "verification_status",
        "relevance_score",
        "last_researched_at",
        "research_notes",
    }
)


def build_recruiter_dedup_key(
    *,
    name: str,
    company_name: str = "",
    public_profile_url: str = "",
    source_url: str = "",
) -> str:
    """Compute a deterministic SHA-256 deduplication key for a recruiter."""
    norm_profile = normalize_url(public_profile_url) if public_profile_url else ""
    if norm_profile:
        return compute_dedup_key("profile", norm_profile)
    norm_name = " ".join((name or "").strip().lower().split())
    norm_company = " ".join((company_name or "").strip().lower().split())
    norm_source = normalize_url(source_url) if source_url else ""
    return compute_dedup_key("recruiter", norm_name, norm_company, norm_source)


def _validate_score(score: float) -> float:
    val = float(score)
    if math.isnan(val) or math.isinf(val) or val < 0.0 or val > 100.0:
        raise ValueError(f"relevance_score must be between 0 and 100 (got {score}).")
    return round(val, 2)


def _validate_url_or_empty(url: str | None, field_name: str) -> str:
    cleaned = (url or "").strip()
    if cleaned and not is_safe_http_url(cleaned):
        raise ValueError(f"Invalid HTTP/HTTPS URL for {field_name}: {cleaned}")
    return cleaned


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_recruiter_payload(session: Session, data: dict[str, Any]) -> None:
    if "verification_status" in data and data["verification_status"] is not None:
        val = str(data["verification_status"])
        if val not in VERIFICATION_STATUSES:
            raise ValueError(
                f"Invalid verification_status '{val}'. Allowed: {', '.join(VERIFICATION_STATUSES)}."
            )
    if "contact_status" in data and data["contact_status"] is not None:
        cval = str(data["contact_status"])
        if cval not in RECRUITER_CONTACT_STATUSES:
            raise ValueError(
                f"Invalid contact_status '{cval}'. Allowed: {', '.join(RECRUITER_CONTACT_STATUSES)}."
            )
    if "relevance_score" in data and data["relevance_score"] is not None:
        data["relevance_score"] = _validate_score(data["relevance_score"])
    if "public_profile_url" in data and data["public_profile_url"] is not None:
        data["public_profile_url"] = _validate_url_or_empty(
            str(data["public_profile_url"]), "public_profile_url"
        )
    if "source_url" in data and data["source_url"] is not None:
        data["source_url"] = _validate_url_or_empty(str(data["source_url"]), "source_url")
    if "last_researched_at" in data:
        data["last_researched_at"] = _ensure_utc(data["last_researched_at"])

    if data.get("company_id"):
        if session.get(Company, data["company_id"]) is None:
            raise ValueError(f"Referenced company_id does not exist: {data['company_id']}")
    if data.get("opportunity_id"):
        if session.get(Opportunity, data["opportunity_id"]) is None:
            raise ValueError(f"Referenced opportunity_id does not exist: {data['opportunity_id']}")


def create_recruiter(
    session: Session,
    *,
    name: str,
    role: str = "",
    company_name: str = "",
    company_id: str | None = None,
    opportunity_id: str | None = None,
    public_profile_url: str = "",
    source_url: str = "",
    public_email: str = "",
    verification_status: str = "needs_verification",
    contact_status: str = "Identified",
    relevance_score: float = 0.0,
    **extra_fields: Any,
) -> Recruiter:
    """Create a validated Recruiter record, preventing duplicates and invalid FKs."""
    cleaned_name = (name or "").strip()
    if not cleaned_name:
        raise ValueError("Recruiter name must not be empty.")

    dedup_key = build_recruiter_dedup_key(
        name=cleaned_name,
        company_name=company_name,
        public_profile_url=public_profile_url,
        source_url=source_url,
    )
    existing = check_duplicate_recruiter(
        session,
        dedup_key=dedup_key,
        public_profile_url=public_profile_url,
        name=cleaned_name,
        company_name=company_name,
    )
    if existing is not None:
        raise ValueError(f"Duplicate recruiter already exists (id={existing.id}, name={existing.name}).")

    payload: dict[str, Any] = {
        "dedup_key": dedup_key,
        "name": cleaned_name,
        "role": role.strip(),
        "company_name": company_name.strip(),
        "company_id": company_id,
        "opportunity_id": opportunity_id,
        "public_profile_url": public_profile_url,
        "source_url": source_url,
        "public_email": public_email.strip(),
        "verification_status": verification_status,
        "contact_status": contact_status,
        "relevance_score": relevance_score,
    }
    for k, v in extra_fields.items():
        if k in EDITABLE_RECRUITER_FIELDS:
            payload[k] = v

    _validate_recruiter_payload(session, payload)
    recruiter = Recruiter(**payload)
    session.add(recruiter)
    session.flush()
    return recruiter


def get_recruiter_by_id(session: Session, recruiter_id: str) -> Recruiter | None:
    return session.get(Recruiter, recruiter_id)


def get_recruiter_by_dedup_key(session: Session, dedup_key: str) -> Recruiter | None:
    return session.scalar(select(Recruiter).where(Recruiter.dedup_key == dedup_key))


def check_duplicate_recruiter(
    session: Session,
    *,
    dedup_key: str | None = None,
    public_profile_url: str | None = None,
    name: str | None = None,
    company_name: str | None = None,
) -> Recruiter | None:
    if dedup_key:
        by_key = get_recruiter_by_dedup_key(session, dedup_key)
        if by_key is not None:
            return by_key
    if public_profile_url and public_profile_url.strip():
        norm = normalize_url(public_profile_url)
        for row in session.scalars(select(Recruiter).where(Recruiter.public_profile_url != "")).all():
            if normalize_url(row.public_profile_url) == norm:
                return row
    if name and name.strip() and company_name and company_name.strip():
        by_pair = session.scalar(
            select(Recruiter).where(
                Recruiter.name.ilike(name.strip()),
                Recruiter.company_name.ilike(company_name.strip()),
            )
        )
        if by_pair is not None:
            return by_pair
    return None


def get_recruiters_by_company(
    session: Session,
    company_id: str,
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[Recruiter]:
    stmt = (
        select(Recruiter)
        .where(Recruiter.company_id == company_id)
        .order_by(desc(Recruiter.relevance_score), asc(Recruiter.name))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def get_recruiters_by_opportunity(
    session: Session,
    opportunity_id: str,
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[Recruiter]:
    stmt = (
        select(Recruiter)
        .where(Recruiter.opportunity_id == opportunity_id)
        .order_by(desc(Recruiter.relevance_score), asc(Recruiter.name))
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def list_recruiters(
    session: Session,
    *,
    search: str | None = None,
    company_id: str | None = None,
    verification_status: str | None = None,
    contact_status: str | None = None,
    min_relevance_score: float | None = None,
    sort_by: Literal["relevance_desc", "name_asc", "newest"] = "relevance_desc",
    limit: int = 50,
    offset: int = 0,
) -> list[Recruiter]:
    """Search, filter, sort, and paginate Recruiter records."""
    stmt = select(Recruiter)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            Recruiter.name.ilike(pattern)
            | Recruiter.role.ilike(pattern)
            | Recruiter.company_name.ilike(pattern)
            | Recruiter.relevance_note.ilike(pattern)
        )
    if company_id:
        stmt = stmt.where(Recruiter.company_id == company_id)
    if verification_status and verification_status != "All":
        stmt = stmt.where(Recruiter.verification_status == verification_status)
    if contact_status and contact_status != "All":
        stmt = stmt.where(Recruiter.contact_status == contact_status)
    if min_relevance_score is not None:
        stmt = stmt.where(Recruiter.relevance_score >= float(min_relevance_score))

    if sort_by == "name_asc":
        stmt = stmt.order_by(asc(Recruiter.name))
    elif sort_by == "newest":
        stmt = stmt.order_by(desc(Recruiter.discovered_at))
    else:
        stmt = stmt.order_by(desc(Recruiter.relevance_score), asc(Recruiter.name))

    return list(session.scalars(stmt.limit(limit).offset(offset)).all())


def search_recruiters(session: Session, query: str, limit: int = 25) -> list[Recruiter]:
    return list_recruiters(session, search=query, limit=limit)


def update_recruiter(
    session: Session,
    recruiter_id: str,
    updates: dict[str, Any],
) -> Recruiter | None:
    recruiter = get_recruiter_by_id(session, recruiter_id)
    if recruiter is None:
        return None
    clean_updates = {k: v for k, v in updates.items() if k in EDITABLE_RECRUITER_FIELDS}
    _validate_recruiter_payload(session, clean_updates)
    for key, value in clean_updates.items():
        setattr(recruiter, key, value)
    session.flush()
    return recruiter


def update_recruiter_verification(
    session: Session,
    recruiter_id: str,
    *,
    verification_status: str,
    research_notes: str | None = None,
    researched_at: datetime | None = None,
) -> Recruiter | None:
    recruiter = get_recruiter_by_id(session, recruiter_id)
    if recruiter is None:
        return None
    updates: dict[str, Any] = {
        "verification_status": verification_status,
        "last_researched_at": researched_at or utc_now(),
    }
    if research_notes is not None:
        updates["research_notes"] = research_notes
    _validate_recruiter_payload(session, updates)
    for key, value in updates.items():
        setattr(recruiter, key, value)
    session.flush()
    return recruiter


def update_recruiter_contact_status(
    session: Session,
    recruiter_id: str,
    contact_status: str,
) -> Recruiter | None:
    return update_recruiter(session, recruiter_id, {"contact_status": contact_status})
