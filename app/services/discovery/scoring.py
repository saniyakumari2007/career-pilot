"""Weighted relevance scoring (0–100) across all 7 specification dimensions.

Weights:
  - Technical relevance:     30
  - Academic eligibility:    15
  - Duration compatibility:  15
  - Location preference:     15
  - Payment / stipend:       10
  - Career growth potential: 10
  - Application deadline:     5
  TOTAL:                    100
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.services.discovery.schemas import (
    EligibilityEvaluation,
    FreshnessAssessment,
    ScoreBreakdown,
)

_HIGH_VALUE_GROWTH_TERMS = (
    "iit",
    "iiit",
    "nit",
    "iisc",
    "drdo",
    "isro",
    "csir",
    "research lab",
    "research internship",
    "microsoft research",
    "google research",
    "nvidia",
    "adobe",
    "amazon",
    "openai",
    "anthropic",
    "deepmind",
    "sarvam",
    "krutrim",
    "generative ai",
    "agentic",
    "llm",
    "rag",
    "foundation model",
)

_DEFAULT_INTEREST_KEYWORDS = (
    "generative ai",
    "genai",
    "agentic ai",
    "multi-agent",
    "machine learning",
    "large language model",
    "llm",
    "rag",
    "retrieval",
    "nlp",
    "natural language",
    "python",
    "software engineering",
    "deep learning",
    "ai",
    "ml",
)


def _score_technical_relevance(
    text: str,
    required_skills: list[str],
    profile: dict[str, Any],
) -> float:
    combined = f"{text} {' '.join(required_skills)}".lower()
    interests = [str(i).lower() for i in profile.get("primary_interests", [])]
    keywords = set(_DEFAULT_INTEREST_KEYWORDS)
    for item in interests:
        keywords.add(item)
        for token in re.split(r"[/,\s]+", item):
            if len(token) >= 3:
                keywords.add(token)

    hits = sum(1 for kw in keywords if kw and re.search(rf"\b{re.escape(kw)}\b", combined))
    if hits == 0:
        return 0.0
    if hits == 1:
        return 8.0
    if hits == 2:
        return 14.0
    if hits == 3:
        return 20.0
    if hits <= 5:
        return 25.0
    return 30.0


def _score_eligibility(evaluation: EligibilityEvaluation) -> float:
    if evaluation.status == "eligible":
        return 15.0
    if evaluation.status == "needs_verification":
        return 7.0
    return 0.0


def _score_duration(duration: str | None, start_window_hint: str | None, text: str) -> float:
    combined = f"{duration or ''} {start_window_hint or ''} {text}".lower()
    has_two_months = bool(
        re.search(r"\b(2\s*months?|two\s*months?|8\s*weeks?|eight\s*weeks?)\b", combined)
    )
    has_may_june = bool(
        re.search(r"\b(may|june|jun)\b", combined) and re.search(r"\b(2027|summer)\b", combined)
    )
    if has_two_months and has_may_june:
        return 15.0
    if has_two_months:
        return 12.0
    if has_may_june or re.search(r"\b(summer internship|2-3 months|6-8 weeks)\b", combined):
        return 9.0
    if duration and duration.lower() not in ("unknown", ""):
        if re.search(r"\b(6\s*months?|six\s*months?|12\s*months?|1\s*year)\b", combined):
            return 3.0
        return 6.0
    return 5.0  # Unknown duration; neutral conservative score


def _score_location(location: str | None, work_mode: str) -> float:
    loc = (location or "").lower()
    mode = (work_mode or "").lower()
    if "noida" in loc:
        return 15.0
    if any(city in loc for city in ("delhi", "ncr", "gurugram", "gurgaon", "faridabad", "ghaziabad")):
        return 13.5
    if ("remote" in mode or "remote" in loc) and ("india" in loc or "remote" == loc.strip() or not loc):
        return 12.0
    if any(
        city in loc
        for city in ("india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "chennai", "kolkata", "amd", "kanpur", "roorkee", "guwahati", "madras", "bombay")
    ):
        return 9.0
    if "unknown" in loc or not loc:
        return 4.0
    return 3.0


def _score_stipend(stipend: str | None, is_paid: bool | None, paid_preferred: bool) -> float:
    if is_paid is True:
        # Reward clearly paid; higher if monthly figure appears >= 15k INR.
        text = (stipend or "").lower()
        nums = [int(n.replace(",", "")) for n in re.findall(r"\b(\d{2,3},\d{3}|\d{5,6})\b", text)]
        if nums and max(nums) >= 25000:
            return 10.0
        if nums and max(nums) >= 15000:
            return 9.0
        return 8.0
    if is_paid is False:
        return 1.0 if paid_preferred else 5.0
    return 4.0  # Unknown stipend


def _score_career_growth(company_name: str, position: str, description: str, source_url: str) -> float:
    combined = f"{company_name} {position} {description} {source_url}".lower()
    hits = sum(1 for term in _HIGH_VALUE_GROWTH_TERMS if term in combined)
    if hits >= 3:
        return 10.0
    if hits == 2:
        return 8.0
    if hits == 1:
        return 6.5
    return 4.0


def _score_deadline(deadline: date | None, freshness: FreshnessAssessment) -> float:
    if deadline is None:
        return 2.5
    if freshness.is_expired:
        return 0.0
    if freshness.days_until_deadline is not None:
        if freshness.days_until_deadline <= 7:
            return 5.0  # Urgent actionable deadline
        if freshness.days_until_deadline <= 30:
            return 4.5
        return 4.0
    return 2.5


def score_opportunity(
    *,
    company_name: str,
    position: str,
    description: str,
    required_skills: list[str],
    source_url: str,
    duration: str | None,
    start_window_hint: str | None,
    location: str | None,
    work_mode: str,
    stipend: str | None,
    is_paid: bool | None,
    deadline: date | None,
    eligibility: EligibilityEvaluation,
    freshness: FreshnessAssessment,
    profile: dict[str, Any] | None = None,
) -> ScoreBreakdown:
    """Compute weighted 0–100 relevance score and full breakdown."""
    prof = profile or {}
    text = f"{position} {description}"
    paid_preferred = bool(prof.get("paid_preferred", True))
    return ScoreBreakdown(
        technical_relevance=_score_technical_relevance(text, required_skills, prof),
        academic_eligibility=_score_eligibility(eligibility),
        duration_compatibility=_score_duration(duration, start_window_hint, text),
        location_preference=_score_location(location, work_mode),
        stipend_payment=_score_stipend(stipend, is_paid, paid_preferred),
        career_growth_potential=_score_career_growth(company_name, position, description, source_url),
        application_deadline=_score_deadline(deadline, freshness),
    )
