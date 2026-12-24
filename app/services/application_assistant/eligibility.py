"""Conservative M6 Eligibility Verification reusing M2 `evaluate_eligibility()`."""

from __future__ import annotations

import re
from typing import Any

from app.database.base import utc_now
from app.database.models import Opportunity, UserProfile
from app.services.application_assistant.schemas import (
    ApplicationEligibilityResult,
    ConfidenceLabel,
    EligibilityLabel,
)
from app.services.discovery.eligibility import evaluate_eligibility

_CGPA_RE = re.compile(r"\b(?:cgpa|gpa)\s*(?:of|>=|:|at least|minimum)?\s*(\d+(?:\.\d+)?)\b", re.I)
_DURATION_MONTHS_RE = re.compile(r"\b(\d+)\s*(?:-\s*(\d+))?\s*months?\b", re.I)
_NON_INDIA_AUTH_RE = re.compile(
    r"\b(us work authorization|us citizens? only|eu citizens? only|uk right to work|cpt/opt required)\b",
    re.I,
)


def _profile_to_dict(profile: UserProfile | None) -> dict[str, Any]:
    if profile is None:
        return {}
    return {
        "degree": profile.degree,
        "university": profile.university,
        "academic_year": profile.academic_year,
        "cgpa": profile.cgpa,
        "primary_interests": list(profile.primary_interests or []),
        "target_window": profile.target_window,
        "preferred_duration": profile.preferred_duration,
        "location_priorities": list(profile.location_priorities or []),
    }


def assess_application_eligibility(
    *,
    opportunity: Opportunity | None = None,
    eligibility_text: str = "",
    description: str = "",
    location: str = "",
    duration: str = "",
    source_url: str = "",
    profile: UserProfile | None = None,
) -> ApplicationEligibilityResult:
    """Assess eligibility conservatively across degree, branch, year, CGPA, duration, dates, location, and skills."""
    eff_elig = eligibility_text or (opportunity.eligibility_text if opportunity else "")
    eff_desc = description or (opportunity.description if opportunity else "")
    eff_loc = location or (opportunity.location if opportunity else "")
    eff_dur = duration or (opportunity.duration if opportunity else "")
    eff_url = source_url or (
        (opportunity.official_apply_url or opportunity.source_url) if opportunity else ""
    )

    base = evaluate_eligibility(
        eligibility_text=eff_elig,
        description=eff_desc,
        location=eff_loc,
        profile=_profile_to_dict(profile),
    )

    combined = f"{eff_elig}\n{eff_desc}\n{eff_dur}\n{eff_loc}".strip()
    evidence = list(base.evidence_snippets)
    missing: list[str] = []
    reasons = list(base.reasons)
    checked: dict[str, str] = {
        "degree_and_year": base.status,
        "branch": "unknown",
        "cgpa": "unknown",
        "duration": "unknown",
        "dates": "unknown",
        "location": "unknown",
        "work_authorization": "unknown",
        "experience": "unknown",
    }

    ineligible_flag = base.status == "ineligible"

    # Branch check
    if re.search(r"\b(cse|computer science|ai|data science|it|software)\b", combined, re.I):
        checked["branch"] = "matches_cse"
        evidence.append("Branch mentions Computer Science / AI / Software.")
    else:
        missing.append("Target academic branch/stream not explicitly stated.")

    # CGPA check
    cgpa_match = _CGPA_RE.search(combined)
    if cgpa_match:
        req_cgpa = float(cgpa_match.group(1))
        user_cgpa = profile.cgpa if profile else None
        if user_cgpa is None:
            checked["cgpa"] = "needs_verification"
            missing.append(f"Requires CGPA >= {req_cgpa}, but user CGPA is not set.")
        elif user_cgpa >= req_cgpa:
            checked["cgpa"] = "eligible"
            evidence.append(f"User CGPA ({user_cgpa}) meets requirement ({req_cgpa}).")
        else:
            checked["cgpa"] = "ineligible"
            ineligible_flag = True
            reasons.append(f"User CGPA ({user_cgpa}) is below stated requirement ({req_cgpa}).")
    else:
        missing.append("Minimum CGPA requirement not specified.")

    # Duration check (user prefers 2 months)
    dur_match = _DURATION_MONTHS_RE.search(combined)
    if dur_match:
        min_m = int(dur_match.group(1))
        max_m = int(dur_match.group(2) or min_m)
        if min_m <= 2 <= max_m:
            checked["duration"] = "matches_2_months"
            evidence.append(f"Duration ({dur_match.group(0)}) compatible with 2-month preference.")
        elif min_m >= 6:
            checked["duration"] = "mismatch_6plus_months"
            reasons.append(f"Stated duration ({dur_match.group(0)}) exceeds 2-month preference.")
        else:
            checked["duration"] = "partial_match"
    else:
        missing.append("Internship duration not specified.")

    # Dates check (May–June 2027)
    if re.search(r"\b(may|june|summer)\b.*\b2027\b", combined, re.I):
        checked["dates"] = "matches_may_june_2027"
        evidence.append("Timeline mentions May/June/Summer 2027.")
    else:
        missing.append("May–June 2027 internship dates not explicitly confirmed.")

    # Location & work authorization
    if _NON_INDIA_AUTH_RE.search(combined):
        checked["work_authorization"] = "ineligible"
        ineligible_flag = True
        reasons.append("Requires non-India work authorization / citizenship.")
    elif re.search(r"\b(noida|delhi|ncr|remote|india|hyderabad|bengaluru|bangalore|pune|chennai)\b", combined, re.I):
        checked["location"] = "india_compatible"
        checked["work_authorization"] = "india_compatible"
        evidence.append("Location/work mode compatible with India.")
    else:
        missing.append("Work location or India eligibility not explicitly confirmed.")

    # Experience
    if re.search(r"\b(0-1 years|no prior experience|fresher|student)\b", combined, re.I):
        checked["experience"] = "entry_level"
    elif re.search(r"\b(minimum \d+\+?\s*years? experience)\b", combined, re.I):
        checked["experience"] = "ineligible"
        ineligible_flag = True
        reasons.append("Requires multi-year prior work experience.")

    result_label: EligibilityLabel
    if ineligible_flag:
        result_label = "Ineligible"
    elif base.status == "eligible" and len(missing) <= 2:
        result_label = "Eligible"
    else:
        result_label = "Needs Verification"

    if not combined:
        confidence: ConfidenceLabel = "Low"
    elif result_label in ("Eligible", "Ineligible") and len(missing) <= 2 and eff_url:
        confidence = "High"
    elif len(evidence) >= 1:
        confidence = "Medium"
    else:
        confidence = "Low"

    reasoning = " ".join(reasons) if reasons else f"Evaluated conservatively as {result_label}."
    return ApplicationEligibilityResult(
        result=result_label,
        confidence=confidence,
        evidence=evidence,
        source_url=eff_url,
        missing_information=missing,
        reasoning=reasoning,
        assessed_at=utc_now(),
        checked_criteria=checked,
    )
