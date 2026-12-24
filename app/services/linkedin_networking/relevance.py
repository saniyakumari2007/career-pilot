"""Deterministic professional relevance scoring for LinkedIn networking (M5).

Evaluates:
- Relevance to technical interests (GenAI, Agentic AI, LLM, RAG, NLP, ML, Python, SWE)
- Relevance to internship & university recruitment
- Company alignment
- Academic / research alignment
- Role relevance (explicitly does NOT reward seniority alone)
- Evidence quality & source freshness

Kept strictly separate from Company Priority Score and Opportunity Fit Score.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from app.database.base import utc_now
from app.database.models import Company, Opportunity, Recruiter, UserProfile
from app.services.linkedin_networking.schemas import (
    ConfidenceLevel,
    NetworkingRelevanceResult,
)

_TECH_KEYWORDS: tuple[str, ...] = (
    "generative ai",
    "genai",
    "agentic",
    "llm",
    "large language model",
    "rag",
    "nlp",
    "natural language",
    "machine learning",
    "deep learning",
    "ai",
    "ml",
    "python",
    "software engineering",
    "data science",
)

_INTERNSHIP_HIRING_RE = re.compile(
    r"\b(university|campus|intern|internship|early[- ]career|student|talent acquisition|"
    r"technical recruiter|tech recruiter|recruiter|hiring coordinator|programme coordinator)\b",
    re.I,
)

_RESEARCH_RE = re.compile(
    r"\b(research|scientist|lab|laboratory|institute|iit|iiit|nit|faculty|professor|fellow)\b",
    re.I,
)

_SENIOR_ONLY_RE = re.compile(r"\b(vp|vice president|cxo|ceo|cto|chief|svp|evp|director)\b", re.I)


def _keyword_hits(text: str, keywords: tuple[str, ...]) -> list[str]:
    lowered = text.lower()
    hits: list[str] = []
    for kw in keywords:
        if re.search(rf"\b{re.escape(kw)}\b", lowered):
            hits.append(kw)
    return hits


def score_networking_relevance(
    recruiter: Recruiter,
    *,
    company: Company | None = None,
    opportunity: Opportunity | None = None,
    profile: UserProfile | None = None,
    as_of: datetime | None = None,
) -> NetworkingRelevanceResult:
    """Compute deterministic 0-100 professional networking relevance and confidence."""
    now = as_of or utc_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    role_text = " ".join(
        part for part in (recruiter.role, recruiter.relevance_note, recruiter.source_note) if part
    )
    company_text = " ".join(
        part
        for part in (
            company.name if company else recruiter.company_name,
            company.domain if company else "",
            company.ai_ml_activities if company else "",
            company.research_activities if company else "",
            company.organization_category if company else "",
        )
        if part
    )
    opp_text = " ".join(
        part
        for part in (
            opportunity.position if opportunity else "",
            opportunity.description if opportunity else "",
        )
        if part
    )

    profile_interests: tuple[str, ...] = _TECH_KEYWORDS
    if profile and profile.primary_interests:
        custom = tuple(i.strip().lower() for i in profile.primary_interests if i and i.strip())
        if custom:
            profile_interests = tuple(dict.fromkeys(custom + _TECH_KEYWORDS))

    missing_evidence: list[str] = []

    # 1. Technical interests alignment (25%)
    tech_hits = _keyword_hits(f"{role_text} {company_text} {opp_text}", profile_interests)
    if tech_hits:
        tech_score = min(100.0, 45.0 + 15.0 * len(tech_hits))
    else:
        tech_score = 20.0
        missing_evidence.append("No explicit AI/ML/GenAI/SWE technical keywords in contact or company context.")

    # 2. Internship / university recruitment relevance (25%)
    hiring_match = bool(_INTERNSHIP_HIRING_RE.search(role_text))
    is_hiring_authority_confirmed = bool(
        re.search(
            r"\b(university|campus|internship|early[- ]career|technical recruiter|talent acquisition)\b",
            role_text,
            re.I,
        )
        and recruiter.verification_status in ("verified", "partially_verified")
    )
    if is_hiring_authority_confirmed:
        internship_score = 92.0
    elif hiring_match:
        internship_score = 72.0
    elif re.search(r"\b(engineering manager|tech lead|ai/?ml lead|ml lead)\b", role_text, re.I):
        internship_score = 58.0
    else:
        internship_score = 25.0
        missing_evidence.append("No explicit internship or university hiring involvement established.")

    # 3. Company alignment (15%)
    if company is not None:
        cat = (company.organization_category or "unknown").lower()
        if cat in ("research_lab", "university", "government"):
            company_score = 90.0
        elif company.ai_ml_activities:
            company_score = 82.0
        elif company.website_url or company.careers_url:
            company_score = 60.0
        else:
            company_score = 40.0
    else:
        company_score = 30.0
        missing_evidence.append("Contact is not linked to a researched company record.")

    # 4. Academic / research alignment (15%)
    research_hits = bool(_RESEARCH_RE.search(f"{role_text} {company_text}"))
    if research_hits:
        academic_score = 88.0
    elif company and company.research_activities:
        academic_score = 72.0
    else:
        academic_score = 35.0

    # 5. Role relevance (10%) — never reward seniority alone
    role_tech_hits = _keyword_hits(role_text, profile_interests)
    if hiring_match:
        role_score = 90.0
    elif re.search(r"\b(ai|ml|genai|nlp|llm|rag|software|python)\b.*\b(engineer|developer|scientist|lead)\b", role_text, re.I):
        role_score = 78.0
    elif _SENIOR_ONLY_RE.search(role_text) and not role_tech_hits and not hiring_match:
        role_score = 30.0
        missing_evidence.append("Senior title alone does not indicate technical or internship hiring relevance.")
    elif recruiter.role and recruiter.role.strip():
        role_score = 50.0
    else:
        role_score = 15.0
        missing_evidence.append("Public professional role is missing or unspecified.")

    # 6. Evidence quality & source freshness (10%)
    ver_status = (recruiter.verification_status or "unverified").lower()
    base_evidence = {
        "verified": 92.0,
        "partially_verified": 70.0,
        "needs_verification": 45.0,
        "unverified": 25.0,
    }.get(ver_status, 25.0)

    if not recruiter.source_url and not recruiter.public_profile_url:
        base_evidence = min(base_evidence, 20.0)
        missing_evidence.append("Missing both source_url and public_profile_url.")

    researched_at = recruiter.last_researched_at or recruiter.discovered_at
    if researched_at is not None:
        if researched_at.tzinfo is None:
            researched_at = researched_at.replace(tzinfo=timezone.utc)
        age_days = max(0, (now - researched_at).days)
        if age_days > 60:
            base_evidence = max(15.0, base_evidence - 25.0)
            missing_evidence.append(f"Contact research is {age_days} days old and needs refresh.")
        elif age_days > 30:
            base_evidence = max(25.0, base_evidence - 10.0)

    factor_scores = {
        "technical_interests": round(tech_score, 2),
        "internship_recruitment": round(internship_score, 2),
        "company_alignment": round(company_score, 2),
        "academic_research_alignment": round(academic_score, 2),
        "role_relevance": round(role_score, 2),
        "evidence_and_freshness": round(base_evidence, 2),
    }

    total_score = round(
        0.25 * tech_score
        + 0.25 * internship_score
        + 0.15 * company_score
        + 0.15 * academic_score
        + 0.10 * role_score
        + 0.10 * base_evidence,
        2,
    )
    total_score = max(0.0, min(100.0, total_score))

    if ver_status == "verified" and len(missing_evidence) <= 1 and (recruiter.source_url or recruiter.public_profile_url):
        confidence: ConfidenceLevel = "High"
    elif ver_status in ("verified", "partially_verified", "needs_verification") and (
        recruiter.source_url or recruiter.public_profile_url
    ):
        confidence = "Medium"
    else:
        confidence = "Low"

    explanation = (
        f"Networking relevance {total_score:.1f}/100 ({confidence} confidence, status={ver_status}). "
        f"Tech={tech_score:.0f}, Hiring={internship_score:.0f}, Company={company_score:.0f}, "
        f"Research={academic_score:.0f}, Role={role_score:.0f}, Evidence={base_evidence:.0f}."
    )

    return NetworkingRelevanceResult(
        score=total_score,
        confidence=confidence,
        explanation=explanation,
        missing_evidence=missing_evidence,
        verification_status=ver_status,
        factor_scores=factor_scores,
        is_hiring_authority_confirmed=is_hiring_authority_confirmed,
    )
