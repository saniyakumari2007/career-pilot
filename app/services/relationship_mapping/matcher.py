"""Deterministic, provenance-grounded matching between Recruiters and Opportunities."""

from __future__ import annotations

import re
from typing import Any

from app.services.recruiter_research.verification import is_exact_or_subdomain
from app.services.relationship_mapping.schemas import (
    RelationshipConfidence,
    RelationshipMatchCandidate,
    RelationshipType,
)
from app.utils.security import is_safe_http_url, normalize_url

_OUTDATED_PATTERN = re.compile(
    r"\b(outdated|former|formerly|ex-|previously at)\b",
    re.I,
)
_CONFLICT_PATTERN = re.compile(r"conflicting company affiliation", re.I)

_UNIVERSITY_HIRING_ROLE = re.compile(
    r"\b(university|campus|internship|early[- ]career|student).*(recruiter|coordinator|program|hiring|relations)\b",
    re.I,
)
_TECH_RECRUITER_ROLE = re.compile(
    r"\b(technical recruiter|tech recruiter|ai recruiter|engineering recruiter|talent acquisition|talent partner|recruiting lead|recruiter)\b",
    re.I,
)
_HR_ROLE = re.compile(r"\b(hr manager|human resources|hrbp|people partner)\b", re.I)
_TECH_LEAD_OR_RESEARCH_ROLE = re.compile(
    r"\b(ai/?ml lead|genai lead|generative ai lead|head of ai|ml lead|nlp lead|applied ai|engineering manager|ml manager|tech lead|research scientist|applied scientist|principal researcher|research engineer|faculty|professor)\b",
    re.I,
)
_NON_HIRING_NOISE = re.compile(
    r"\b(sales|marketing|account executive|finance|legal|facilities|payroll|customer support|business development)\b",
    re.I,
)

# Specific technical domain tokens (no generic words like "team" or "software")
_TECH_DOMAIN_TOKENS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("generative ai", re.compile(r"\b(generative ai|genai)\b", re.I)),
    ("agentic ai", re.compile(r"\b(agentic|multi[- ]agent)\b", re.I)),
    ("llm", re.compile(r"\b(llms?|large language models?)\b", re.I)),
    ("rag", re.compile(r"\b(rag|retrieval[- ]augmented)\b", re.I)),
    ("nlp", re.compile(r"\b(nlp|natural language)\b", re.I)),
    ("machine learning", re.compile(r"\b(machine learning|deep learning|\bml\b)\b", re.I)),
    ("computer vision", re.compile(r"\b(computer vision|opencv)\b", re.I)),
    ("robotics", re.compile(r"\b(robotics|autonomous systems)\b", re.I)),
    ("python", re.compile(r"\b(python|pytorch|tensorflow|fastapi|langgraph|langchain)\b", re.I)),
    ("frontend", re.compile(r"\b(frontend|react|angular|vue|css|ui/ux)\b", re.I)),
    ("backend", re.compile(r"\b(backend|microservices|golang|java|distributed systems)\b", re.I)),
    ("data engineering", re.compile(r"\b(data engineering|spark|kafka|etl)\b", re.I)),
)


def _extract_domain_tokens(text: str) -> set[str]:
    return {name for name, pat in _TECH_DOMAIN_TOKENS if pat.search(text or "")}


def _clean_sources(*urls: str) -> list[str]:
    out: list[str] = []
    for u in urls:
        cleaned = (u or "").strip()
        if cleaned and is_safe_http_url(cleaned) and cleaned not in out:
            out.append(cleaned)
    return out


def normalize_company_name(name: str | None) -> str:
    """Normalize company name for exact comparison (collapses whitespace and punctuation)."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def match_domain_exact(candidate_domain: str, company_domain: str) -> bool:
    """Exact or valid subdomain match preventing suffix spoofing."""
    return is_exact_or_subdomain(candidate_domain, company_domain)


def evaluate_recruiter_opportunity_match(
    *,
    recruiter: dict[str, Any],
    opportunity: dict[str, Any],
) -> RelationshipMatchCandidate | None:
    """Deterministically evaluate whether a recruiter/contact maps to an opportunity.

    Returns `None` when the contact should be excluded (cross-company, non-hiring role,
    outdated bio, or unrelated technical specialization).
    """
    rec_company_id = str(recruiter.get("company_id") or "").strip()
    opp_company_id = str(opportunity.get("company_id") or "").strip()
    if not rec_company_id or not opp_company_id or rec_company_id != opp_company_id:
        return None

    rec_id = str(recruiter["id"])
    opp_id = str(opportunity["id"])
    role = str(recruiter.get("role") or "").strip()
    notes = str(recruiter.get("research_notes") or "").strip()
    rel_note = str(recruiter.get("relevance_note") or "").strip()
    ver_status = str(recruiter.get("verification_status") or "needs_verification")
    rec_source = str(recruiter.get("source_url") or "").strip()
    rec_profile = str(recruiter.get("public_profile_url") or "").strip()
    opp_source = str(opportunity.get("source_url") or "").strip()
    opp_apply = str(opportunity.get("official_apply_url") or "").strip()

    # Exclude outdated contacts conservatively
    if _OUTDATED_PATTERN.search(f"{role} {notes}"):
        return None

    # Exclude non-hiring roles unless explicit hiring/internship signal exists
    if _NON_HIRING_NOISE.search(role) and not re.search(r"\b(recruit|hiring|intern|talent)\b", role, re.I):
        return None

    rec_text = f"{role} {rel_note} {notes}"
    opp_text = " ".join(
        [
            str(opportunity.get("position") or ""),
            str(opportunity.get("description") or ""),
            " ".join(str(s) for s in (opportunity.get("required_skills") or [])),
        ]
    )

    rec_domains = _extract_domain_tokens(rec_text)
    opp_domains = _extract_domain_tokens(opp_text)
    shared_domains = sorted(rec_domains & opp_domains)

    # Check explicit source-page or programme connection
    norm_rec_src = normalize_url(rec_source) if rec_source else ""
    norm_opp_urls = {normalize_url(u) for u in (opp_source, opp_apply) if u}
    same_programme_page = bool(norm_rec_src and norm_rec_src in norm_opp_urls)

    opp_pos_lower = str(opportunity.get("position") or "").strip().lower()
    explicit_in_notes = bool(
        opp_pos_lower
        and len(opp_pos_lower) >= 6
        and opp_pos_lower in f"{rel_note} {notes}".lower()
    )

    has_conflict = bool(_CONFLICT_PATTERN.search(notes))
    sources = _clean_sources(rec_source, rec_profile, opp_source, opp_apply)

    if has_conflict:
        return RelationshipMatchCandidate(
            company_id=rec_company_id,
            recruiter_id=rec_id,
            opportunity_id=opp_id,
            relationship_type="needs_verification",
            confidence_level="low",
            match_score=30.0,
            verification_status="needs_verification",
            evidence_summary=(
                f"{recruiter.get('name')} ({role or 'Unknown role'}) has a conflicting company affiliation; "
                "requires manual verification before outreach."
            ),
            source_urls=sources,
            is_confirmed=False,
        )

    # 1. Explicit role contact (appears on exact opportunity/programme page or explicitly named for it)
    if same_programme_page or explicit_in_notes:
        base_score = 92.0 if not shared_domains else 96.0
        if ver_status in ("needs_verification", "unverified"):
            base_score = round(base_score * 0.85, 2)
        conf: RelationshipConfidence = "high" if ver_status == "verified" else "medium"
        return RelationshipMatchCandidate(
            company_id=rec_company_id,
            recruiter_id=rec_id,
            opportunity_id=opp_id,
            relationship_type="explicit_role_contact",
            confidence_level=conf,
            match_score=base_score,
            verification_status=ver_status,
            evidence_summary=(
                f"Explicit source connection between {recruiter.get('name')} ({role}) "
                f"and '{opportunity.get('position')}'."
            ),
            source_urls=sources,
            is_confirmed=(ver_status == "verified" or same_programme_page),
        )

    # 2. Technical Lead / Engineering Manager / Researcher -> ONLY match when domain overlaps!
    is_tech_role = bool(_TECH_RECRUITER_ROLE.search(role) or _TECH_LEAD_OR_RESEARCH_ROLE.search(role))
    if _TECH_LEAD_OR_RESEARCH_ROLE.search(role) and not _TECH_RECRUITER_ROLE.search(role):
        if not shared_domains:
            # Unrelated technical specialization (e.g. AI/ML Lead vs Frontend/Finance role) -> do NOT match
            return None
        score = min(92.0, 68.0 + 8.0 * len(shared_domains))
        if ver_status in ("needs_verification", "unverified"):
            score = round(score * 0.85, 2)
        conf = "high" if (ver_status == "verified" and len(shared_domains) >= 2) else "medium"
        return RelationshipMatchCandidate(
            company_id=rec_company_id,
            recruiter_id=rec_id,
            opportunity_id=opp_id,
            relationship_type="department_or_domain_match",
            confidence_level=conf,
            match_score=score,
            verification_status=ver_status,
            evidence_summary=(
                f"Potential domain match: {recruiter.get('name')} ({role}) shares technical domain(s) "
                f"[{', '.join(shared_domains)}] with '{opportunity.get('position')}'."
            ),
            source_urls=sources,
            is_confirmed=False,
        )

    # 3. University / Campus / Technical Recruiter
    if _UNIVERSITY_HIRING_ROLE.search(role) or _TECH_RECRUITER_ROLE.search(role):
        is_uni = bool(_UNIVERSITY_HIRING_ROLE.search(role))
        rel_type: RelationshipType = "university_hiring_match" if is_uni else "department_or_domain_match"
        score = 78.0 if is_uni else 72.0
        if shared_domains:
            score = min(92.0, score + 6.0 * len(shared_domains))
        if ver_status in ("needs_verification", "unverified"):
            score = round(score * 0.85, 2)
        conf = "medium" if ver_status in ("verified", "partially_verified") else "low"
        return RelationshipMatchCandidate(
            company_id=rec_company_id,
            recruiter_id=rec_id,
            opportunity_id=opp_id,
            relationship_type=rel_type,
            confidence_level=conf,
            match_score=score,
            verification_status=ver_status,
            evidence_summary=(
                f"Potential hiring match: {recruiter.get('name')} ({role}) at same company"
                + (f" with overlapping domains [{', '.join(shared_domains)}]." if shared_domains else ".")
            ),
            source_urls=sources,
            is_confirmed=False,
        )

    # 4. General HR contact (low confidence, clearly labeled potential)
    if _HR_ROLE.search(role) or is_tech_role:
        return RelationshipMatchCandidate(
            company_id=rec_company_id,
            recruiter_id=rec_id,
            opportunity_id=opp_id,
            relationship_type="general_company_contact",
            confidence_level="low",
            match_score=48.0 if ver_status == "verified" else 40.0,
            verification_status=ver_status,
            evidence_summary=(
                f"General HR/company contact ({role}) at same organization; "
                "specific internship ownership not confirmed."
            ),
            source_urls=sources,
            is_confirmed=False,
        )

    # Role unknown or lacks hiring evidence -> exclude rather than guessing
    return None
