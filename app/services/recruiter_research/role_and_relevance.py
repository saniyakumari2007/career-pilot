"""Deterministic role classification and 0–100 relevance evaluation for contacts."""

from __future__ import annotations

import re
from typing import Any

from app.services.recruiter_research.schemas import (
    ExtractedRecruiterContact,
    RecruiterRelevanceResult,
    RecruiterRoleCategory,
    RecruiterVerificationResult,
)

_ROLE_RULES: tuple[tuple[RecruiterRoleCategory, re.Pattern[str], float], ...] = (
    (
        "university_coordinator",
        re.compile(r"\b(university|campus|internship|early[- ]career|student).*(recruiter|coordinator|program|hiring|relations)\b", re.I),
        92.0,
    ),
    (
        "technical_recruiter",
        re.compile(r"\b(technical recruiter|tech recruiter|ai recruiter|engineering recruiter|staffing)\b", re.I),
        88.0,
    ),
    (
        "talent_acquisition",
        re.compile(r"\b(talent acquisition|talent partner|people operations|recruiting lead|recruiter)\b", re.I),
        82.0,
    ),
    (
        "ai_ml_lead",
        re.compile(r"\b(ai/?ml lead|genai lead|generative ai lead|head of ai|ml lead|nlp lead|applied ai lead|llm lead)\b", re.I),
        80.0,
    ),
    (
        "engineering_manager",
        re.compile(r"\b(engineering manager|ml manager|ai manager|software manager|tech lead|director of engineering)\b", re.I),
        74.0,
    ),
    (
        "researcher",
        re.compile(r"\b(research scientist|applied scientist|principal researcher|research engineer|faculty|professor)\b", re.I),
        72.0,
    ),
    (
        "hr_professional",
        re.compile(r"\b(hr manager|human resources|hr business partner|hrbp|people partner)\b", re.I),
        68.0,
    ),
)

_EARLY_CAREER_SIGNALS = re.compile(
    r"\b(intern|internship|university|campus|early[- ]career|summer|fellowship|student|b\.?tech|undergraduate)\b",
    re.I,
)
_TECH_AI_SIGNALS = re.compile(
    r"\b(generative ai|genai|agentic|llm|rag|nlp|machine learning|ai|ml|python|software engineering|deep learning)\b",
    re.I,
)
_NON_TECH_NOISE = re.compile(
    r"\b(sales|marketing|account executive|finance|legal|facilities|payroll|customer support)\b",
    re.I,
)


def classify_and_score_recruiter(
    *,
    contact: ExtractedRecruiterContact,
    verification: RecruiterVerificationResult,
    profile: dict[str, Any] | None = None,
) -> RecruiterRelevanceResult:
    """Deterministically classify role and compute bounded 0–100 relevance score.

    Does NOT equate executive seniority (e.g. CEO/VP) with internship hiring authority.
    """
    role_text = (contact.role or "").strip()
    combined = " ".join(
        [
            role_text,
            contact.department_or_team,
            " ".join(contact.technical_specialization),
            contact.evidence_excerpt,
        ]
    ).strip()

    if not role_text and not combined:
        return RecruiterRelevanceResult(
            role_category="unknown",
            relevance_score=15.0,
            relevance_note="Insufficient role or hiring evidence; needs manual review.",
            matched_signals=[],
        )

    role_cat: RecruiterRoleCategory = "other"
    base_score = 35.0
    signals: list[str] = []

    if _NON_TECH_NOISE.search(role_text) and not _TECH_AI_SIGNALS.search(role_text):
        return RecruiterRelevanceResult(
            role_category="other",
            relevance_score=15.0,
            relevance_note=f"Role '{role_text}' appears outside technical or internship recruitment.",
            matched_signals=[],
        )

    for cat, pattern, score in _ROLE_RULES:
        if pattern.search(role_text):
            role_cat = cat
            base_score = score
            signals.append(f"role_category={cat}")
            break
    else:
        if not role_text:
            role_cat = "unknown"
            base_score = 25.0

    # Bonus for explicit internship/university hiring or AI/ML/Python relevance
    if _EARLY_CAREER_SIGNALS.search(combined):
        base_score = min(100.0, base_score + 8.0)
        signals.append("internship_or_early_career_signal")

    user_interests = [str(i).lower() for i in ((profile or {}).get("primary_interests") or [])]
    if _TECH_AI_SIGNALS.search(combined) or any(
        term in combined.lower() for term in user_interests if len(term) >= 3
    ):
        base_score = min(100.0, base_score + 6.0)
        signals.append("ai_ml_python_domain_match")

    # Apply conservative penalties for unverified/conflicting/outdated provenance
    if verification.has_conflicting_affiliation:
        base_score = min(base_score, 40.0)
        signals.append("capped_due_to_conflicting_affiliation")
    elif verification.is_outdated:
        base_score = min(base_score, 35.0)
        signals.append("capped_due_to_outdated_bio")
    elif verification.verification_status == "needs_verification":
        base_score = round(base_score * 0.80, 2)
    elif verification.verification_status == "unverified":
        base_score = round(base_score * 0.85, 2)

    final_score = max(0.0, min(100.0, round(base_score, 2)))
    note_parts = [f"Category: {role_cat}"]
    if signals:
        note_parts.append(f"Signals: {', '.join(signals)}")
    if verification.notes:
        note_parts.append(verification.notes[0])

    return RecruiterRelevanceResult(
        role_category=role_cat,
        relevance_score=final_score,
        relevance_note=" | ".join(note_parts),
        matched_signals=signals,
    )
