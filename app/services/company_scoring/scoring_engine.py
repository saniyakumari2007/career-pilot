"""Deterministic Company Priority Scoring Engine & Explanation Builder."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from app.services.company_scoring.confidence import assess_company_confidence
from app.services.company_scoring.factor_evaluators import (
    evaluate_academic_alignment,
    evaluate_career_growth_potential,
    evaluate_compensation_potential,
    evaluate_internship_track_record,
    evaluate_location_suitability,
    evaluate_research_recency,
    evaluate_technical_relevance,
)
from app.services.company_scoring.schemas import (
    FACTOR_WEIGHTS,
    CompanyScoreResult,
    FactorEvaluation,
    LinkedOpportunityFitSummary,
)
from app.services.discovery.freshness import assess_freshness


def compute_dependency_fingerprint(
    *,
    company: dict[str, Any],
    profile: dict[str, Any],
    opportunities: list[dict[str, Any]],
) -> str:
    """Compute a deterministic SHA-256 fingerprint over all scoring dependencies."""
    payload = {
        "company": {
            "name": company.get("name"),
            "organization_category": company.get("organization_category"),
            "verification_status": company.get("verification_status"),
            "locations": sorted(str(x) for x in (company.get("locations") or [])),
            "headquarters_location": company.get("headquarters_location"),
            "primary_products": company.get("primary_products"),
            "ai_ml_activities": company.get("ai_ml_activities"),
            "research_activities": company.get("research_activities"),
            "technical_domains": sorted(str(x) for x in (company.get("technical_domains") or [])),
            "relevant_departments": sorted(str(x) for x in (company.get("relevant_departments") or [])),
            "internship_availability": company.get("internship_availability"),
            "internship_information": company.get("internship_information"),
            "recruitment_info": company.get("recruitment_info"),
            "hiring_signals": sorted(str(x) for x in (company.get("hiring_signals") or [])),
            "source_urls": sorted(str(x) for x in (company.get("source_urls") or [])),
            "careers_url": company.get("careers_url"),
            "last_researched_at": str(company.get("last_researched_at") or ""),
        },
        "profile": {
            "academic_year": profile.get("academic_year"),
            "degree": profile.get("degree"),
            "cgpa": profile.get("cgpa"),
            "primary_interests": sorted(str(x) for x in (profile.get("primary_interests") or [])),
            "target_window": profile.get("target_window"),
            "preferred_duration": profile.get("preferred_duration"),
            "location_priorities": list(profile.get("location_priorities") or []),
            "paid_preferred": bool(profile.get("paid_preferred", True)),
        },
        "opportunities": sorted(
            [
                {
                    "id": str(o.get("id") or ""),
                    "relevance_score": float(o.get("relevance_score") or 0.0),
                    "deadline": str(o.get("deadline") or ""),
                    "application_status": str(o.get("application_status") or ""),
                }
                for o in opportunities
            ],
            key=lambda x: x["id"],
        ),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def summarize_linked_opportunities(
    opportunities: list[dict[str, Any]],
    *,
    now_utc: datetime,
) -> LinkedOpportunityFitSummary:
    """Summarize M2 opportunity-level fit scores separately from company priority."""
    if not opportunities:
        return LinkedOpportunityFitSummary(
            linked_count=0,
            active_count=0,
            note="No linked internship opportunities currently recorded; company score reflects organizational relevance.",
        )

    active_scores: list[float] = []
    for opp in opportunities:
        fresh = assess_freshness(
            deadline=opp.get("deadline"),
            last_checked_at=opp.get("updated_at") or opp.get("discovered_at"),
            today=now_utc.date(),
        )
        if not fresh.is_expired:
            active_scores.append(float(opp.get("relevance_score") or 0.0))

    if not active_scores:
        return LinkedOpportunityFitSummary(
            linked_count=len(opportunities),
            active_count=0,
            note=f"{len(opportunities)} linked opportunity(s) exist, but all are currently expired.",
        )

    return LinkedOpportunityFitSummary(
        linked_count=len(opportunities),
        active_count=len(active_scores),
        best_opportunity_score=round(max(active_scores), 2),
        average_opportunity_score=round(sum(active_scores) / len(active_scores), 2),
        note=f"{len(active_scores)} active linked opportunity(s) evaluated separately by M2 scoring.",
    )


def _build_explanation_and_recommendations(
    *,
    company_name: str,
    final_score: float,
    normalized_observed: float,
    factors: list[FactorEvaluation],
    confidence_level: str,
    missing_factors: list[str],
    linked_summary: LinkedOpportunityFitSummary,
) -> tuple[str, list[str]]:
    strengths = [
        f.evidence[0]
        for f in factors
        if f.effective_score is not None and f.effective_score >= 70.0 and f.evidence
    ]
    mismatches = [
        f.evidence[0]
        for f in factors
        if f.data_status == "confirmed_mismatch" and f.evidence
    ]

    parts: list[str] = [
        f"{company_name} received a Company Priority Score of {final_score:.1f}/100 "
        f"(observed-evidence average: {normalized_observed:.1f}/100; confidence: {confidence_level})."
    ]
    if strengths:
        parts.append("Strengths: " + " ".join(strengths[:3]))
    if mismatches:
        parts.append("Mismatches: " + " ".join(mismatches[:2]))
    if missing_factors:
        parts.append(f"Missing information: {', '.join(missing_factors)}.")
    if linked_summary.active_count > 0 and linked_summary.best_opportunity_score is not None:
        parts.append(
            f"Separate M2 Opportunity Fit: best active opening is {linked_summary.best_opportunity_score:.1f}/100 "
            f"({linked_summary.active_count} active)."
        )

    recs: list[str] = []
    if missing_factors:
        recs.append(f"Research or verify missing factors: {', '.join(missing_factors)}.")
    if confidence_level in ("low", "insufficient_evidence"):
        recs.append("Verify official website, careers page, and primary sources before prioritizing outreach.")
    if any(f.factor_key == "source_and_research_recency" and f.raw_score is not None and f.raw_score < 50.0 for f in factors):
        recs.append("Refresh company intelligence (existing research is stale).")
    if not recs:
        recs.append("Evidence is current and well-supported; ready for recruiter research or opportunity monitoring.")

    return " ".join(parts), recs


def evaluate_company_priority(
    *,
    company: dict[str, Any],
    profile: dict[str, Any],
    opportunities: list[dict[str, Any]] | None = None,
    now_utc: datetime | None = None,
    stale_days: int = 14,
) -> CompanyScoreResult:
    """Deterministically compute Company Priority Score (0–100), confidence, and explanation."""
    assert round(sum(FACTOR_WEIGHTS.values()), 6) == 100.0, "Factor weights must sum to 100."
    ref_now = now_utc or datetime.now(timezone.utc)
    opps = opportunities or []

    factors = [
        evaluate_technical_relevance(company, profile),
        evaluate_internship_track_record(company),
        evaluate_academic_alignment(company, profile),
        evaluate_location_suitability(company, profile),
        evaluate_compensation_potential(company, profile),
        evaluate_career_growth_potential(company),
        evaluate_research_recency(company, now_utc=ref_now, stale_days=stale_days),
    ]

    observed = [f for f in factors if f.data_status != "missing" and f.effective_score is not None]
    observed_weight = sum(f.weight for f in observed)

    if observed_weight <= 0.0:
        normalized_observed = 0.0
        coverage_factor = 0.0
        final_score = 0.0
    else:
        weighted_sum = sum(float(f.effective_score) * f.weight for f in observed)
        normalized_observed = round(weighted_sum / observed_weight, 2)
        coverage_factor = round(0.5 + 0.5 * (observed_weight / 100.0), 4)
        final_score = max(0.0, min(100.0, round(normalized_observed * coverage_factor, 2)))

    confidence = assess_company_confidence(
        company=company,
        factors=factors,
        now_utc=ref_now,
        stale_days=stale_days,
    )
    linked_summary = summarize_linked_opportunities(opps, now_utc=ref_now)
    explanation, recommendations = _build_explanation_and_recommendations(
        company_name=str(company.get("name") or "Unknown"),
        final_score=final_score,
        normalized_observed=normalized_observed,
        factors=factors,
        confidence_level=confidence.level,
        missing_factors=confidence.missing_factors,
        linked_summary=linked_summary,
    )
    fingerprint = compute_dependency_fingerprint(
        company=company,
        profile=profile,
        opportunities=opps,
    )

    return CompanyScoreResult(
        company_id=str(company.get("id") or ""),
        company_name=str(company.get("name") or "Unknown"),
        company_priority_score=final_score,
        normalized_observed_score=normalized_observed,
        coverage_factor=coverage_factor,
        factor_evaluations=factors,
        confidence=confidence,
        linked_opportunity_fit=linked_summary,
        explanation=explanation,
        recommendations=recommendations,
        dependency_fingerprint=fingerprint,
    )
