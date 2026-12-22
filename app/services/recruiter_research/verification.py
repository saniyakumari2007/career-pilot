"""Identity, domain-provenance, affiliation, and freshness verification for recruiters.

Rules enforced:
- Exact normalized-domain matching prevents suffix spoofing (`evil-sarvam.ai` != `sarvam.ai`).
- Restricted profile URLs (e.g., LinkedIn) discovered in permitted snippets may be stored
  without scraping/accessing them, and are never marked independently verified.
- Outdated official biographies are never promoted to verified current employment.
"""

from __future__ import annotations

import re

from app.services.discovery.http_utils import extract_domain, is_restricted_domain
from app.services.recruiter_research.schemas import (
    ExtractedRecruiterContact,
    RecruiterVerificationResult,
    VerificationStatus,
)
from app.utils.security import is_safe_http_url

_OUTDATED_BIO_PATTERN = re.compile(
    r"\b(former|formerly|ex-|previously at|left in 20\d\d|alumni speaker 202[0-4]|201\d[-–]202[0-3])\b",
    re.I,
)

_CURRENT_EMPLOYMENT_PATTERN = re.compile(
    r"\b(currently|presently|serves as|leads|is the|at present|works at|member of|team at)\b",
    re.I,
)


def is_exact_or_subdomain(candidate_domain: str, target_domain: str) -> bool:
    """Return True only if `candidate_domain` equals `target_domain` or is its subdomain."""
    cand = (candidate_domain or "").strip().lower().lstrip(".")
    targ = (target_domain or "").strip().lower().lstrip(".")
    if not cand or not targ:
        return False
    return cand == targ or cand.endswith(f".{targ}")


def verify_recruiter_contact(
    *,
    contact: ExtractedRecruiterContact,
    target_company_name: str,
    target_company_domain: str = "",
    is_mock: bool = False,
) -> RecruiterVerificationResult:
    """Evaluate verification status conservatively from provenance and affiliation signals."""
    notes: list[str] = list(contact.uncertainty_flags)
    source_domain = extract_domain(contact.source_url) if contact.source_url else ""
    is_official = is_exact_or_subdomain(source_domain, target_company_domain)
    is_third_party = bool(source_domain) and not is_official

    has_profile = bool(contact.public_profile_url and is_safe_http_url(contact.public_profile_url))
    restricted_profile = bool(has_profile and is_restricted_domain(contact.public_profile_url))
    if restricted_profile:
        notes.append(
            "Profile URL is on a restricted platform (discovered via permitted snippet; not accessed or scraped)."
        )

    excerpt = f"{contact.role} {contact.evidence_excerpt}".strip()
    is_outdated = contact.is_outdated_bio or bool(_OUTDATED_BIO_PATTERN.search(excerpt))
    if is_outdated:
        notes.append("Source contains outdated/former role indicators; current employment not confirmed.")

    extracted_co = (contact.company_name or "").strip().lower()
    target_co = (target_company_name or "").strip().lower()
    company_mismatch = bool(
        extracted_co and target_co and target_co not in extracted_co and extracted_co not in target_co
    )
    has_conflict = contact.conflicting_company_detected or company_mismatch
    if has_conflict:
        notes.append(
            f"Conflicting company affiliation detected (extracted='{contact.company_name}', target='{target_company_name}')."
        )

    current_confirmed = (
        is_official
        and not is_outdated
        and not has_conflict
        and (contact.has_current_employment_signal or bool(_CURRENT_EMPLOYMENT_PATTERN.search(excerpt)) or bool(contact.role))
    )

    if is_mock:
        status: VerificationStatus = "unverified"
        notes.append("[MOCK TEST DATA] Synthetic fixture; not externally verified.")
    elif contact.extraction_method == "heuristic_fallback":
        status = "needs_verification"
    elif has_conflict or is_outdated:
        status = "needs_verification"
    elif is_official and current_confirmed and bool(contact.role):
        # Official company page with role & no outdated/conflict signals
        status = "verified"
    elif is_official or (is_third_party and bool(contact.source_url) and not has_conflict):
        status = "partially_verified"
        if is_third_party:
            notes.append("Found on third-party public source; verify current employment on official company site.")
    else:
        status = "needs_verification"

    return RecruiterVerificationResult(
        verification_status=status,
        is_official_company_source=is_official,
        is_third_party_source=is_third_party,
        has_accessible_profile_url=has_profile and not restricted_profile,
        is_restricted_profile_url=restricted_profile,
        current_employment_confirmed=current_confirmed,
        is_outdated=is_outdated,
        has_conflicting_affiliation=has_conflict,
        has_explicit_public_email=bool(contact.public_email),
        notes=list(dict.fromkeys(n.strip() for n in notes if n.strip())),
    )
