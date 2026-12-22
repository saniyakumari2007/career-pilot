"""Independent evidence confidence assessment for Company Priority Scoring."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.company_scoring.schemas import (
    ConfidenceAssessment,
    ConfidenceLevel,
    FactorEvaluation,
)
from app.services.discovery.http_utils import extract_domain


def assess_company_confidence(
    *,
    company: dict[str, Any],
    factors: list[FactorEvaluation],
    now_utc: datetime | None = None,
    stale_days: int = 14,
) -> ConfidenceAssessment:
    """Assess evidence reliability independently from the priority score."""
    ref_now = now_utc or datetime.now(timezone.utc)
    verification = str(company.get("verification_status") or "needs_verification")
    source_urls = [str(u).strip() for u in (company.get("source_urls") or []) if str(u).strip()]
    last_res = company.get("last_researched_at")

    total_weight = sum(f.weight for f in factors)
    observed = [f for f in factors if f.data_status != "missing"]
    observed_weight = sum(f.weight for f in observed)
    coverage_pct = round((observed_weight / total_weight) * 100.0, 2) if total_weight > 0 else 0.0
    missing_factors = [f.label for f in factors if f.data_status == "missing"]

    # Freshness evaluation
    if last_res is None:
        freshness_status = "never_researched"
        freshness_pts = 0.0
    else:
        ts = last_res.replace(tzinfo=timezone.utc) if last_res.tzinfo is None else last_res
        age = max(0, (ref_now - ts).days)
        if age <= stale_days:
            freshness_status = "fresh"
            freshness_pts = 20.0
        else:
            freshness_status = "stale"
            freshness_pts = 8.0

    # Verification quality points (max 40)
    ver_pts_map = {
        "verified": 40.0,
        "partially_verified": 28.0,
        "needs_verification": 14.0,
        "unverified": 8.0,
    }
    ver_pts = ver_pts_map.get(verification, 10.0)

    # Completeness points (max 30)
    comp_pts = round(30.0 * (coverage_pct / 100.0), 2)

    # Source credibility points (max 10)
    domains = {extract_domain(u) for u in source_urls if u}
    company_domain = str(company.get("domain") or "").strip().lower()
    has_official_domain = bool(company_domain and any(company_domain in d for d in domains))
    source_pts = 10.0 if has_official_domain else (5.0 if source_urls else 0.0)

    # Check for conflicting domains in source_urls vs company.domain
    has_conflicts = bool(
        company_domain
        and len(domains) >= 3
        and not any(company_domain in d for d in domains)
    )
    conflict_penalty = 15.0 if has_conflicts else 0.0

    conf_score = max(0.0, min(100.0, round(ver_pts + comp_pts + freshness_pts + source_pts - conflict_penalty, 2)))

    reasons: list[str] = [
        f"Verification status: {verification}.",
        f"Evidence coverage: {coverage_pct:.0f}% ({len(observed)}/{len(factors)} factors observed).",
        f"Research freshness: {freshness_status}.",
    ]
    if has_conflicts:
        reasons.append("Potential domain/source conflict detected across recorded URLs.")

    if len(observed) == 0 or (verification in ("needs_verification", "unverified") and coverage_pct < 25.0):
        level: ConfidenceLevel = "insufficient_evidence"
    elif conf_score >= 75.0 and verification == "verified" and not has_conflicts:
        level = "high"
    elif conf_score >= 45.0:
        level = "medium"
    else:
        level = "low"

    return ConfidenceAssessment(
        level=level,
        confidence_score=conf_score,
        evidence_coverage_pct=coverage_pct,
        observed_factor_count=len(observed),
        missing_factors=missing_factors,
        source_quality=f"{len(source_urls)} source URL(s); official_domain_match={has_official_domain}",
        freshness_status=freshness_status,
        has_conflicts=has_conflicts,
        reasons=reasons,
    )
