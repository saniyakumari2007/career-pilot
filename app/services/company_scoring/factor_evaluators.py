"""Deterministic organization-level factor evaluators for Company Priority Scoring."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.services.company_scoring.schemas import (
    FACTOR_WEIGHTS,
    FactorDataStatus,
    FactorEvaluation,
)

_CORE_TECHNICAL_KEYWORDS = (
    "generative ai",
    "genai",
    "agentic ai",
    "multi-agent",
    "large language model",
    "llm",
    "rag",
    "retrieval-augmented",
    "nlp",
    "natural language processing",
    "machine learning",
    "deep learning",
    "computer vision",
    "robotics",
    "data science",
    "python",
    "software engineering",
)

_MARKETING_BUZZWORD_ONLY = re.compile(
    r"\b(ai[- ]powered|ai[- ]driven|leveraging ai|powered by ai|next[- ]gen ai)\b",
    re.I,
)


def _verification_damping(verification_status: str) -> tuple[float, FactorDataStatus]:
    if verification_status == "verified":
        return 1.0, "verified_evidence"
    if verification_status == "partially_verified":
        return 0.92, "partial_evidence"
    if verification_status == "needs_verification":
        return 0.80, "partial_evidence"
    return 0.70, "partial_evidence"


def _safe_sources(company: dict[str, Any]) -> list[str]:
    urls = [str(u).strip() for u in (company.get("source_urls") or []) if str(u).strip()]
    for key in ("website_url", "careers_url"):
        val = str(company.get(key) or "").strip()
        if val and val not in urls:
            urls.append(val)
    return urls[:8]


def evaluate_technical_relevance(
    company: dict[str, Any],
    profile: dict[str, Any],
) -> FactorEvaluation:
    """Factor 1 (30%): Organization's grounded technical alignment with user interests."""
    weight = FACTOR_WEIGHTS["technical_relevance"]
    sources = _safe_sources(company)
    domains = [str(d).strip() for d in (company.get("technical_domains") or []) if str(d).strip()]
    depts = [str(d).strip() for d in (company.get("relevant_departments") or []) if str(d).strip()]
    ai_ml = str(company.get("ai_ml_activities") or "").strip()
    research = str(company.get("research_activities") or "").strip()
    products = str(company.get("primary_products") or "").strip()

    substantive_text = " ".join([*domains, *depts, ai_ml, research]).strip()
    all_text = f"{substantive_text} {products}".strip()

    if not all_text:
        return FactorEvaluation(
            factor_key="technical_relevance",
            label="Technical Relevance",
            weight=weight,
            data_status="missing",
            missing_reason="No technical domains, AI/ML activities, or research details recorded.",
        )

    interests = [str(i).lower() for i in (profile.get("primary_interests") or []) if str(i).strip()]
    keywords = set(_CORE_TECHNICAL_KEYWORDS)
    for item in interests:
        keywords.add(item)
        for token in re.split(r"[/,\s]+", item):
            if len(token) >= 3:
                keywords.add(token)

    matched_terms = sorted(
        {kw for kw in keywords if kw and re.search(rf"\b{re.escape(kw)}\b", all_text.lower())}
    )

    # Guard against marketing-only AI buzzwords without substantive technical domains/teams
    has_substantive_backing = bool(domains or depts or research or len(ai_ml) >= 25)
    is_marketing_only = bool(_MARKETING_BUZZWORD_ONLY.search(products)) and not has_substantive_backing

    if is_marketing_only:
        raw = 25.0
        evidence = ["Only generic AI marketing phrasing in product summary; no concrete AI/ML teams or domains."]
    elif not matched_terms:
        raw = 15.0
        evidence = ["Technical profile recorded, but no overlap with user's AI/ML/GenAI/Python interests."]
        return FactorEvaluation(
            factor_key="technical_relevance",
            label="Technical Relevance",
            weight=weight,
            data_status="confirmed_mismatch",
            raw_score=raw,
            effective_score=raw,
            evidence=evidence,
            source_urls=sources,
        )
    else:
        count = len(matched_terms)
        if count >= 6:
            raw = 96.0
        elif count >= 4:
            raw = 86.0
        elif count >= 2:
            raw = 72.0
        else:
            raw = 55.0
        if has_substantive_backing and (domains or research):
            raw = min(100.0, raw + 4.0)
        evidence = [f"Matched technical areas: {', '.join(matched_terms[:8])}."]

    damp, d_status = _verification_damping(str(company.get("verification_status") or "needs_verification"))
    if is_marketing_only:
        d_status = "partial_evidence"
    eff = round(raw * damp, 2)
    return FactorEvaluation(
        factor_key="technical_relevance",
        label="Technical Relevance",
        weight=weight,
        data_status=d_status,
        raw_score=raw,
        effective_score=eff,
        evidence=evidence,
        source_urls=sources,
    )


def evaluate_internship_track_record(company: dict[str, Any]) -> FactorEvaluation:
    """Factor 2 (15%): Organization's internship programme presence & openness (never penalizes missing)."""
    weight = FACTOR_WEIGHTS["internship_track_record"]
    sources = _safe_sources(company)
    avail = str(company.get("internship_availability") or "unknown")
    info = str(company.get("internship_information") or "").strip()
    recruit = str(company.get("recruitment_info") or "").strip()
    signals = [str(s).strip() for s in (company.get("hiring_signals") or []) if str(s).strip()]
    cat = str(company.get("organization_category") or "unknown")

    if avail == "confirmed_available":
        raw = 95.0
        evidence = [info or "Confirmed internship programme/openings documented."]
    elif avail == "historical_openings":
        raw = 75.0
        evidence = [info or "Organization has documented historical internship programmes."]
    elif avail == "needs_verification" and (info or signals or recruit):
        raw = 60.0
        evidence = [info or "; ".join(signals[:3]) or recruit]
    elif cat in ("university", "research_lab", "government") and (recruit or company.get("careers_url")):
        raw = 65.0
        evidence = [f"Institutional ({cat}) career/training page present; verify seasonal internship cycle."]
    elif avail in ("unknown", "no_current_opening_found") and not info and not signals:
        return FactorEvaluation(
            factor_key="internship_track_record",
            label="Internship Programme Presence",
            weight=weight,
            data_status="missing",
            missing_reason=(
                "No current internship programme details confirmed yet "
                "(absence of search hits does not imply zero internships)."
            ),
        )
    else:
        return FactorEvaluation(
            factor_key="internship_track_record",
            label="Internship Programme Presence",
            weight=weight,
            data_status="missing",
            missing_reason="Internship availability remains unconfirmed.",
        )

    damp, d_status = _verification_damping(str(company.get("verification_status") or "needs_verification"))
    return FactorEvaluation(
        factor_key="internship_track_record",
        label="Internship Programme Presence",
        weight=weight,
        data_status=d_status,
        raw_score=raw,
        effective_score=round(raw * damp, 2),
        evidence=evidence,
        source_urls=sources,
    )


def evaluate_academic_alignment(
    company: dict[str, Any],
    profile: dict[str, Any],
) -> FactorEvaluation:
    """Factor 3 (15%): Organization-level academic alignment (undergrad/B.Tech CSE suitability)."""
    weight = FACTOR_WEIGHTS["academic_alignment"]
    sources = _safe_sources(company)
    text = " ".join(
        [
            str(company.get("internship_information") or ""),
            str(company.get("recruitment_info") or ""),
            str(company.get("research_activities") or ""),
        ]
    ).strip()

    if not text:
        return FactorEvaluation(
            factor_key="academic_alignment",
            label="Academic Alignment",
            weight=weight,
            data_status="missing",
            missing_reason="No organization-level academic eligibility or student-programme criteria stated.",
        )

    lower = text.lower()
    if re.search(r"\b(phd only|doctoral only|postdoc only|experienced hires only)\b", lower):
        return FactorEvaluation(
            factor_key="academic_alignment",
            label="Academic Alignment",
            weight=weight,
            data_status="confirmed_mismatch",
            raw_score=10.0,
            effective_score=10.0,
            evidence=["Organization criteria indicate PhD-only or experienced-hires-only focus."],
            source_urls=sources,
        )

    has_btech_or_ug = bool(
        re.search(r"\b(b\.?tech|undergraduate|2nd[- ]year|3rd[- ]year|pre[- ]final|bachelor|cse|computer science|student)\b", lower)
    )
    if not has_btech_or_ug:
        return FactorEvaluation(
            factor_key="academic_alignment",
            label="Academic Alignment",
            weight=weight,
            data_status="missing",
            missing_reason="Academic degree/year requirements not explicitly stated.",
        )

    if re.search(r"\b(2nd[- ]year|second[- ]year|3rd[- ]year|third[- ]year|pre[- ]final|all years)\b", lower):
        raw = 95.0
        ev = ["Explicitly welcomes 2nd/3rd-year or pre-final B.Tech/undergraduate students."]
    else:
        raw = 72.0
        ev = ["Mentions B.Tech/undergraduate students; exact academic-year rule needs verification."]

    damp, d_status = _verification_damping(str(company.get("verification_status") or "needs_verification"))
    return FactorEvaluation(
        factor_key="academic_alignment",
        label="Academic Alignment",
        weight=weight,
        data_status=d_status,
        raw_score=raw,
        effective_score=round(raw * damp, 2),
        evidence=ev,
        source_urls=sources,
    )


def evaluate_location_suitability(
    company: dict[str, Any],
    profile: dict[str, Any],
) -> FactorEvaluation:
    """Factor 4 (15%): Organization office locations matched to user location priorities."""
    weight = FACTOR_WEIGHTS["location_suitability"]
    sources = _safe_sources(company)
    locs = [str(l).strip() for l in (company.get("locations") or []) if str(l).strip()]
    hq = str(company.get("headquarters_location") or "").strip()
    if hq and hq not in locs:
        locs.append(hq)

    if not locs:
        return FactorEvaluation(
            factor_key="location_suitability",
            label="Location Suitability",
            weight=weight,
            data_status="missing",
            missing_reason="No office or internship locations recorded for this organization.",
        )

    joined = " | ".join(locs).lower()
    if "noida" in joined:
        raw = 100.0
        ev = [f"Noida presence confirmed ({', '.join(locs)})."]
    elif any(c in joined for c in ("delhi", "ncr", "gurugram", "gurgaon", "faridabad", "ghaziabad")):
        raw = 90.0
        ev = [f"Delhi NCR presence confirmed ({', '.join(locs)})."]
    elif "remote" in joined and ("india" in joined or "remote" == joined.strip()):
        raw = 80.0
        ev = [f"Remote India option noted ({', '.join(locs)})."]
    elif any(c in joined for c in ("india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "chennai", "kolkata")):
        raw = 65.0
        ev = [f"Indian location outside Delhi NCR ({', '.join(locs)})."]
    else:
        raw = 25.0
        return FactorEvaluation(
            factor_key="location_suitability",
            label="Location Suitability",
            weight=weight,
            data_status="confirmed_mismatch",
            raw_score=raw,
            effective_score=raw,
            evidence=[f"Locations ({', '.join(locs)}) appear outside preferred Indian regions."],
            source_urls=sources,
        )

    damp, d_status = _verification_damping(str(company.get("verification_status") or "needs_verification"))
    return FactorEvaluation(
        factor_key="location_suitability",
        label="Location Suitability",
        weight=weight,
        data_status=d_status,
        raw_score=raw,
        effective_score=round(raw * damp, 2),
        evidence=ev,
        source_urls=sources,
    )


def evaluate_compensation_potential(
    company: dict[str, Any],
    profile: dict[str, Any],
) -> FactorEvaluation:
    """Factor 5 (10%): Organization-level paid internship evidence (never confuses FT salary)."""
    weight = FACTOR_WEIGHTS["compensation_and_paid_potential"]
    sources = _safe_sources(company)
    info = " ".join(
        [
            str(company.get("internship_information") or ""),
            str(company.get("recruitment_info") or ""),
        ]
    ).strip()

    if not info:
        return FactorEvaluation(
            factor_key="compensation_and_paid_potential",
            label="Paid Internship Potential",
            weight=weight,
            data_status="missing",
            missing_reason="No internship stipend or paid-programme information recorded.",
        )

    lower = info.lower()
    if re.search(r"\bunpaid\b", lower) and not re.search(r"\bpaid\b", lower):
        raw = 15.0 if profile.get("paid_preferred", True) else 50.0
        return FactorEvaluation(
            factor_key="compensation_and_paid_potential",
            label="Paid Internship Potential",
            weight=weight,
            data_status="confirmed_mismatch",
            raw_score=raw,
            effective_score=raw,
            evidence=["Source mentions unpaid internship terms."],
            source_urls=sources,
        )

    if re.search(r"\b(paid|stipend|fellowship|₹|inr|rs\.?)\b", lower):
        raw = 90.0
        ev = ["Explicitly references paid internship or stipend support."]
    else:
        return FactorEvaluation(
            factor_key="compensation_and_paid_potential",
            label="Paid Internship Potential",
            weight=weight,
            data_status="missing",
            missing_reason="Internship compensation not explicitly stated.",
        )

    damp, d_status = _verification_damping(str(company.get("verification_status") or "needs_verification"))
    return FactorEvaluation(
        factor_key="compensation_and_paid_potential",
        label="Paid Internship Potential",
        weight=weight,
        data_status=d_status,
        raw_score=raw,
        effective_score=round(raw * damp, 2),
        evidence=ev,
        source_urls=sources,
    )


def evaluate_career_growth_potential(company: dict[str, Any]) -> FactorEvaluation:
    """Factor 6 (10%): Evidence of R&D depth, technical teams, and mentorship quality (never fame alone)."""
    weight = FACTOR_WEIGHTS["career_growth_potential"]
    sources = _safe_sources(company)
    research = str(company.get("research_activities") or "").strip()
    ai_ml = str(company.get("ai_ml_activities") or "").strip()
    depts = [str(d).strip() for d in (company.get("relevant_departments") or []) if str(d).strip()]
    domains = [str(d).strip() for d in (company.get("technical_domains") or []) if str(d).strip()]
    cat = str(company.get("organization_category") or "unknown")

    evidence_points: list[str] = []
    score = 35.0
    if research:
        score += 25.0
        evidence_points.append("Documented research & innovation activities.")
    if ai_ml:
        score += 15.0
        evidence_points.append("Active AI/ML engineering work.")
    if depts:
        score += 15.0
        evidence_points.append(f"Identified technical teams ({', '.join(depts[:3])}).")
    if cat in ("research_lab", "university", "government"):
        score += 10.0
        evidence_points.append(f"High-value research/institutional category ({cat}).")

    if not evidence_points and not domains:
        return FactorEvaluation(
            factor_key="career_growth_potential",
            label="Career Growth Potential",
            weight=weight,
            data_status="missing",
            missing_reason="Insufficient evidence of engineering complexity, R&D, or technical teams.",
        )

    raw = min(100.0, score)
    damp, d_status = _verification_damping(str(company.get("verification_status") or "needs_verification"))
    return FactorEvaluation(
        factor_key="career_growth_potential",
        label="Career Growth Potential",
        weight=weight,
        data_status=d_status,
        raw_score=raw,
        effective_score=round(raw * damp, 2),
        evidence=evidence_points or [f"Technical domains: {', '.join(domains[:4])}."],
        source_urls=sources,
    )


def evaluate_research_recency(
    company: dict[str, Any],
    *,
    now_utc: datetime | None = None,
    stale_days: int = 14,
) -> FactorEvaluation:
    """Factor 7 (5%): Freshness of company research & availability of official careers page."""
    weight = FACTOR_WEIGHTS["source_and_research_recency"]
    sources = _safe_sources(company)
    ref_now = now_utc or datetime.now(timezone.utc)
    last_res = company.get("last_researched_at")

    if last_res is None:
        return FactorEvaluation(
            factor_key="source_and_research_recency",
            label="Source & Research Recency",
            weight=weight,
            data_status="missing",
            missing_reason="Company has not completed an initial research run yet.",
        )

    if last_res.tzinfo is None:
        last_res = last_res.replace(tzinfo=timezone.utc)
    age_days = max(0, (ref_now - last_res).days)
    has_careers = bool(str(company.get("careers_url") or "").strip())

    if age_days <= stale_days and has_careers:
        raw = 95.0
        ev = [f"Researched {age_days} day(s) ago with official careers URL."]
    elif age_days <= stale_days:
        raw = 75.0
        ev = [f"Researched {age_days} day(s) ago; careers page not yet confirmed."]
    else:
        raw = 40.0
        ev = [f"Research is {age_days} day(s) old (exceeds {stale_days}-day freshness window)."]

    _, d_status = _verification_damping(str(company.get("verification_status") or "needs_verification"))
    return FactorEvaluation(
        factor_key="source_and_research_recency",
        label="Source & Research Recency",
        weight=weight,
        data_status=d_status,
        raw_score=raw,
        effective_score=raw,
        evidence=ev,
        source_urls=sources,
    )
