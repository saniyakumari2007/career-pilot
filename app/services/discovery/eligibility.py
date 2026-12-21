"""Profile-grounded three-state eligibility filter.

CRITICAL RULE: Never assume eligibility. Missing or ambiguous requirements
always evaluate to `needs_verification`.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.discovery.schemas import EligibilityEvaluation

_INELIGIBLE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(phd only|doctoral students? only|pursuing a ph\.?d)\b", re.I), "Requires PhD / doctoral enrolment."),
    (re.compile(r"\b(m\.?tech only|masters? students? only|postgraduate only|mba only)\b", re.I), "Requires postgraduate degree."),
    (re.compile(r"\b(final[- ]year only|4th[- ]year only|fourth[- ]year only|graduating in 2026|graduating in 2027 only)\b", re.I), "Restricted to final-year / earlier graduation batch."),
    (re.compile(r"\b(already graduated|full[- ]time graduates? only|minimum 2\+? years? experience|3\+? years? experience)\b", re.I), "Requires completed degree or multi-year industry experience."),
    (re.compile(r"\b(us citizens? only|eu citizens? only|must reside in (?:the )?(?:us|usa|uk|canada|europe))\b", re.I), "Geographic/citizenship restriction outside India."),
)

_ELIGIBLE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(2nd[- ]year|second[- ]year|sophomore)\b", re.I), "Explicitly mentions 2nd-year / sophomore students."),
    (re.compile(r"\b(3rd[- ]year|third[- ]year|pre[- ]final)\b", re.I), "Explicitly mentions 3rd-year / pre-final students (matches progressing 2nd→3rd year)."),
    (re.compile(r"\b(2nd|3rd|second|third)[- /]*(?:or|and|/|,)[- /]*(?:3rd|4th|third|fourth)[- ]year\b", re.I), "Explicitly includes 2nd/3rd year undergraduates."),
    (re.compile(r"\b(all years?|any year of study|open to all undergraduates?)\b", re.I), "Open to all undergraduate years."),
    (re.compile(r"\b(currently enrolled in b\.?tech|b\.?tech.*(?:cse|computer science|ai)|undergraduate students?.*computer science)\b", re.I), "Matches currently enrolled B.Tech CSE undergraduate."),
)

_SOFT_AMBIGUITY_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(b\.?tech|undergraduate|student|intern)\b", re.I), "Mentions students/undergraduates without stating exact eligible year."),
)


def evaluate_eligibility(
    *,
    eligibility_text: str,
    description: str = "",
    location: str | None = None,
    profile: dict[str, Any] | None = None,
) -> EligibilityEvaluation:
    """Evaluate eligibility conservatively against the user profile."""
    combined = f"{eligibility_text or ''}\n{description or ''}".strip()
    if not combined:
        return EligibilityEvaluation(
            status="needs_verification",
            reasons=["No eligibility statement found in source."],
            evidence_snippets=[],
        )

    ineligible_reasons: list[str] = []
    ineligible_snippets: list[str] = []
    for pattern, reason in _INELIGIBLE_PATTERNS:
        match = pattern.search(combined)
        if match:
            ineligible_reasons.append(reason)
            ineligible_snippets.append(match.group(0))

    # Check if eligibility text explicitly mentions an incompatible degree year
    # when profile is 2nd->3rd year B.Tech.
    academic_year = str((profile or {}).get("academic_year", "")).lower()
    if ineligible_reasons:
        # Guard against mixed phrasing like "final or pre-final year".
        if re.search(r"pre[- ]final", combined, re.I) and all(
            "final-year" in r.lower() for r in ineligible_reasons
        ):
            pass
        elif "phd" not in academic_year:
            return EligibilityEvaluation(
                status="ineligible",
                reasons=ineligible_reasons,
                evidence_snippets=ineligible_snippets,
            )

    eligible_reasons: list[str] = []
    eligible_snippets: list[str] = []
    for pattern, reason in _ELIGIBLE_PATTERNS:
        match = pattern.search(combined)
        if match:
            eligible_reasons.append(reason)
            eligible_snippets.append(match.group(0))

    if eligible_reasons:
        # Require explicit year or explicit B.Tech CSE enrolment for eligible.
        if any("2nd" in r or "3rd" in r or "all undergraduate" in r or "B.Tech CSE" in r for r in eligible_reasons):
            return EligibilityEvaluation(
                status="eligible",
                reasons=eligible_reasons,
                evidence_snippets=eligible_snippets,
            )

    # Check location mismatch outside India if not remote
    if location and re.search(r"\b(san francisco|new york|london|berlin|singapore|seattle|austin)\b", location, re.I):
        if not re.search(r"\b(remote|india|global)\b", combined, re.I):
            return EligibilityEvaluation(
                status="needs_verification",
                reasons=[f"Location '{location}' may be outside India; verify remote/visa eligibility."],
                evidence_snippets=[location],
            )

    soft_reasons = [reason for pattern, reason in _SOFT_AMBIGUITY_PATTERNS if pattern.search(combined)]
    if not soft_reasons:
        soft_reasons = ["Eligibility criteria not clearly specified; manual verification required."]
    return EligibilityEvaluation(
        status="needs_verification",
        reasons=soft_reasons,
        evidence_snippets=[],
    )
