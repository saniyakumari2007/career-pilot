"""Repository for persistent Company intelligence records, validation, and opportunity linking."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlparse

from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    INTERNSHIP_AVAILABILITY_STATUSES,
    ORGANIZATION_CATEGORIES,
    RESEARCH_STATUSES,
    VERIFICATION_STATUSES,
    Company,
    Opportunity,
)
from app.utils.security import compute_dedup_key, is_safe_http_url

EDITABLE_COMPANY_FIELDS: frozenset[str] = frozenset(
    {
        "name",
        "website_url",
        "careers_url",
        "domain",
        "primary_products",
        "ai_ml_activities",
        "relevant_departments",
        "recruitment_info",
        "hiring_signals",
        "verification_status",
        "source_urls",
        "last_researched_at",
        "organization_category",
        "locations",
        "headquarters_location",
        "research_activities",
        "technical_domains",
        "internship_availability",
        "internship_information",
        "internship_last_checked_at",
        "company_priority_score",
        "company_score_breakdown",
        "company_score_explanation",
        "company_score_updated_at",
        "research_status",
        "research_last_error",
        "research_version",
    }
)


def normalize_company_domain(domain_or_url: str | None) -> str:
    """Normalize a domain or URL into a lowercase hostname without leading 'www.'."""
    raw = (domain_or_url or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        host = urlparse(raw).netloc.lower()
    else:
        host = raw.split("/")[0].split("?")[0].lower()
    if ":" in host:
        host = host.split(":", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    return host.strip()


def build_company_dedup_key(name: str, domain_or_url: str | None = None) -> str:
    """Compute deterministic SHA-256 deduplication key for a company."""
    norm_domain = normalize_company_domain(domain_or_url)
    norm_name = " ".join((name or "").strip().lower().split())
    if norm_domain:
        return compute_dedup_key("domain", norm_domain)
    return compute_dedup_key("name", norm_name)


def _validate_score(score: float, field_name: str = "score") -> float:
    val = float(score)
    if math.isnan(val) or math.isinf(val) or val < 0.0 or val > 100.0:
        raise ValueError(f"{field_name} must be between 0 and 100 (got {score}).")
    return round(val, 2)


def _validate_choice(value: str, allowed: tuple[str, ...], field_name: str) -> str:
    if value not in allowed:
        raise ValueError(f"Invalid {field_name} '{value}'. Allowed: {', '.join(allowed)}.")
    return value


def _validate_optional_url(url: str | None, field_name: str) -> str:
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


def _validate_company_payload(data: dict[str, Any]) -> None:
    if "organization_category" in data and data["organization_category"] is not None:
        _validate_choice(
            str(data["organization_category"]),
            ORGANIZATION_CATEGORIES,
            "organization_category",
        )
    if "verification_status" in data and data["verification_status"] is not None:
        _validate_choice(
            str(data["verification_status"]),
            VERIFICATION_STATUSES,
            "verification_status",
        )
    if "internship_availability" in data and data["internship_availability"] is not None:
        _validate_choice(
            str(data["internship_availability"]),
            INTERNSHIP_AVAILABILITY_STATUSES,
            "internship_availability",
        )
    if "research_status" in data and data["research_status"] is not None:
        _validate_choice(
            str(data["research_status"]),
            RESEARCH_STATUSES,
            "research_status",
        )
    if "company_priority_score" in data and data["company_priority_score"] is not None:
        data["company_priority_score"] = _validate_score(
            data["company_priority_score"], "company_priority_score"
        )
    for url_field in ("website_url", "careers_url"):
        if url_field in data and data[url_field] is not None:
            data[url_field] = _validate_optional_url(str(data[url_field]), url_field)
    if "source_urls" in data and data["source_urls"] is not None:
        data["source_urls"] = [
            _validate_optional_url(str(u), "source_urls[]")
            for u in data["source_urls"]
            if str(u).strip()
        ]
    for dt_field in ("last_researched_at", "internship_last_checked_at", "company_score_updated_at"):
        if dt_field in data:
            data[dt_field] = _ensure_utc(data[dt_field])


def create_company(
    session: Session,
    *,
    name: str,
    website_url: str = "",
    careers_url: str = "",
    domain: str = "",
    organization_category: str = "unknown",
    verification_status: str = "needs_verification",
    internship_availability: str = "unknown",
    research_status: str = "pending",
    company_priority_score: float = 0.0,
    **extra_fields: Any,
) -> Company:
    """Create a validated Company record if no duplicate exists."""
    cleaned_name = (name or "").strip()
    if not cleaned_name:
        raise ValueError("Company name must not be empty.")

    norm_domain = normalize_company_domain(domain or website_url or careers_url)
    dedup_key = build_company_dedup_key(cleaned_name, norm_domain)

    existing = check_duplicate_company(
        session,
        dedup_key=dedup_key,
        name=cleaned_name,
        domain=norm_domain,
    )
    if existing is not None:
        raise ValueError(f"Duplicate company already exists (id={existing.id}, name={existing.name}).")

    payload: dict[str, Any] = {
        "dedup_key": dedup_key,
        "name": cleaned_name,
        "website_url": website_url,
        "careers_url": careers_url,
        "domain": norm_domain,
        "organization_category": organization_category,
        "verification_status": verification_status,
        "internship_availability": internship_availability,
        "research_status": research_status,
        "company_priority_score": company_priority_score,
    }
    for k, v in extra_fields.items():
        if k in EDITABLE_COMPANY_FIELDS:
            payload[k] = v

    _validate_company_payload(payload)
    company = Company(**payload)
    session.add(company)
    session.flush()
    return company


def get_company_by_id(session: Session, company_id: str) -> Company | None:
    return session.get(Company, company_id)


def get_company_by_dedup_key(session: Session, dedup_key: str) -> Company | None:
    return session.scalar(select(Company).where(Company.dedup_key == dedup_key))


def get_company_by_domain(session: Session, domain_or_url: str) -> Company | None:
    norm = normalize_company_domain(domain_or_url)
    if not norm:
        return None
    return session.scalar(select(Company).where(Company.domain == norm))


def check_duplicate_company(
    session: Session,
    *,
    dedup_key: str | None = None,
    name: str | None = None,
    domain: str | None = None,
) -> Company | None:
    """Return an existing Company matching dedup_key, normalized domain, or case-insensitive name."""
    if dedup_key:
        by_key = get_company_by_dedup_key(session, dedup_key)
        if by_key is not None:
            return by_key
    if domain:
        by_domain = get_company_by_domain(session, domain)
        if by_domain is not None:
            return by_domain
    if name and name.strip():
        by_name = session.scalar(
            select(Company).where(Company.name.ilike(name.strip()))
        )
        if by_name is not None:
            return by_name
    return None


def list_companies(
    session: Session,
    *,
    search: str | None = None,
    organization_category: str | None = None,
    verification_status: str | None = None,
    location: str | None = None,
    internship_availability: str | None = None,
    min_priority_score: float | None = None,
    max_priority_score: float | None = None,
    sort_by: Literal["score_desc", "name_asc", "recently_researched"] = "score_desc",
    limit: int = 50,
    offset: int = 0,
) -> list[Company]:
    """Search, filter, sort, and paginate persisted Company records."""
    stmt = select(Company)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            Company.name.ilike(pattern)
            | Company.domain.ilike(pattern)
            | Company.primary_products.ilike(pattern)
            | Company.ai_ml_activities.ilike(pattern)
            | Company.research_activities.ilike(pattern)
        )
    if organization_category and organization_category != "All":
        stmt = stmt.where(Company.organization_category == organization_category)
    if verification_status and verification_status != "All":
        stmt = stmt.where(Company.verification_status == verification_status)
    if internship_availability and internship_availability != "All":
        stmt = stmt.where(Company.internship_availability == internship_availability)
    if min_priority_score is not None:
        stmt = stmt.where(Company.company_priority_score >= float(min_priority_score))
    if max_priority_score is not None:
        stmt = stmt.where(Company.company_priority_score <= float(max_priority_score))

    if sort_by == "name_asc":
        stmt = stmt.order_by(asc(Company.name))
    elif sort_by == "recently_researched":
        stmt = stmt.order_by(Company.last_researched_at.is_(None), desc(Company.last_researched_at))
    else:
        stmt = stmt.order_by(desc(Company.company_priority_score), asc(Company.name))

    # Location filter checks headquarters_location and JSON locations list portably in Python
    # before applying pagination slice when a location filter is active.
    if location and location.strip():
        target = location.strip().lower()
        candidates = list(session.scalars(stmt).all())
        filtered = [
            c
            for c in candidates
            if target in (c.headquarters_location or "").lower()
            or any(target in str(loc).lower() for loc in (c.locations or []))
        ]
        return filtered[offset : offset + limit]

    return list(session.scalars(stmt.limit(limit).offset(offset)).all())


def search_companies(session: Session, query: str, limit: int = 25) -> list[Company]:
    """Convenience search wrapper over `list_companies`."""
    return list_companies(session, search=query, limit=limit)


def update_company(
    session: Session,
    company_id: str,
    updates: dict[str, Any],
) -> Company | None:
    """Apply validated partial updates to an existing Company."""
    company = get_company_by_id(session, company_id)
    if company is None:
        return None
    clean_updates = {k: v for k, v in updates.items() if k in EDITABLE_COMPANY_FIELDS}
    if "domain" in clean_updates and clean_updates["domain"]:
        clean_updates["domain"] = normalize_company_domain(str(clean_updates["domain"]))
    _validate_company_payload(clean_updates)
    for key, value in clean_updates.items():
        setattr(company, key, value)
    session.flush()
    return company


def update_company_research_status(
    session: Session,
    company_id: str,
    *,
    research_status: str,
    last_error: str = "",
    researched_at: datetime | None = None,
    increment_version: bool = False,
) -> Company | None:
    """Update a company's research lifecycle status and freshness timestamp."""
    _validate_choice(research_status, RESEARCH_STATUSES, "research_status")
    company = get_company_by_id(session, company_id)
    if company is None:
        return None
    company.research_status = research_status
    company.research_last_error = last_error
    if researched_at is not None:
        company.last_researched_at = _ensure_utc(researched_at)
    elif research_status == "completed":
        company.last_researched_at = utc_now()
    if increment_version:
        company.research_version = int(company.research_version or 0) + 1
    session.flush()
    return company


def update_company_score(
    session: Session,
    company_id: str,
    *,
    priority_score: float,
    score_breakdown: dict[str, float] | None = None,
    score_explanation: str = "",
    updated_at: datetime | None = None,
) -> Company | None:
    """Persist validated company priority score (0–100), breakdown, and explanation."""
    validated = _validate_score(priority_score, "company_priority_score")
    company = get_company_by_id(session, company_id)
    if company is None:
        return None
    company.company_priority_score = validated
    if score_breakdown is not None:
        company.company_score_breakdown = {
            str(k): float(v) for k, v in score_breakdown.items()
        }
    company.company_score_explanation = score_explanation
    company.company_score_updated_at = _ensure_utc(updated_at) or utc_now()
    session.flush()
    return company


def link_opportunity_to_company(
    session: Session,
    opportunity_id: str,
    company_id: str,
) -> Opportunity | None:
    """Safely associate an Opportunity with an existing Company (returns None if either is missing)."""
    company = get_company_by_id(session, company_id)
    opp = session.get(Opportunity, opportunity_id)
    if company is None or opp is None:
        return None
    opp.company_id = company.id
    session.flush()
    return opp
