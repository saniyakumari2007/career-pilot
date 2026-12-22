"""Source verification and provenance evaluation for Company Intelligence.

IMPORTANT: Institutional domain classification is supporting evidence only —
it never automatically proves that every extracted claim is verified.
"""

from __future__ import annotations

import re
from collections import Counter

from app.services.company_intelligence.schemas import (
    SourceVerificationResult,
    VerificationStatus,
)
from app.services.discovery.career_page_finder import classify_career_source
from app.services.discovery.http_utils import extract_domain, is_restricted_domain
from app.services.discovery.schemas import SearchResult
from app.utils.security import is_safe_http_url, normalize_url

_THIRD_PARTY_NEWS_OR_SOCIAL = (
    "wikipedia.org",
    "crunchbase.com",
    "ambitionbox.com",
    "glassdoor.com",
    "glassdoor.co.in",
    "indeed.com",
    "naukri.com",
    "internshala.com",
    "unstop.com",
    "yourstory.com",
    "inc42.com",
    "techcrunch.com",
)


def _company_tokens(company_name: str) -> list[str]:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", company_name.lower())
    stop = {"pvt", "ltd", "limited", "inc", "corp", "llc", "technologies", "labs", "ai", "india", "the"}
    tokens = [t for t in cleaned.split() if len(t) >= 3 and t not in stop]
    return tokens or [t for t in cleaned.split() if len(t) >= 2]


def _is_third_party_domain(domain: str) -> bool:
    return any(domain == d or domain.endswith(f".{d}") for d in _THIRD_PARTY_NEWS_OR_SOCIAL)


def verify_company_sources(
    *,
    company_name: str,
    search_results: list[SearchResult],
    candidate_website_url: str = "",
    candidate_careers_url: str = "",
    is_mock: bool = False,
) -> SourceVerificationResult:
    """Evaluate search results to identify official website, careers page, and conflicts."""
    if not search_results:
        return SourceVerificationResult(
            verification_status="needs_verification",
            notes=["No search results available to verify sources."],
        )

    tokens = _company_tokens(company_name)
    all_urls: list[str] = []
    credible_urls: list[str] = []
    official_candidates: list[tuple[int, str, str]] = []  # (priority, url, domain)
    careers_candidates: list[tuple[int, str, str]] = []
    institutional_hints: list[str] = []

    for hit in search_results:
        url = (hit.url or "").strip()
        if not is_safe_http_url(url) or is_restricted_domain(url):
            continue
        norm = normalize_url(url)
        if norm not in all_urls:
            all_urls.append(norm)

        domain = extract_domain(url)
        classified = classify_career_source(url, hit.title)
        is_third_party = _is_third_party_domain(domain) or (
            classified is not None and classified.category == "third_party_other"
        )

        if not is_third_party:
            if norm not in credible_urls:
                credible_urls.append(norm)

        domain_matches_name = any(tok in domain for tok in tokens)
        if classified and classified.category in ("government_research", "academic_institution"):
            institutional_hints.append(f"{classified.category}:{domain}")

        if not is_third_party and (domain_matches_name or (classified and classified.is_official)):
            priority = 2 if domain_matches_name else 1
            if classified and classified.category in ("government_research", "academic_institution"):
                priority += 1
            official_candidates.append((priority, norm, domain))
            if classified and classified.is_official:
                careers_candidates.append((priority, norm, domain))

    # Validate LLM-suggested URLs strictly against observed domains/URLs
    observed_domains = {extract_domain(u) for u in all_urls}
    notes: list[str] = []

    official_website = ""
    verified_domain = ""
    if official_candidates:
        official_candidates.sort(key=lambda x: x[0], reverse=True)
        verified_domain = official_candidates[0][2]
        # Prefer root/about URL from verified domain if candidate_website_url matches it
        if candidate_website_url and is_safe_http_url(candidate_website_url):
            cand_dom = extract_domain(candidate_website_url)
            if cand_dom == verified_domain:
                official_website = normalize_url(candidate_website_url)
        if not official_website:
            official_website = f"https://{verified_domain}"
    elif candidate_website_url and is_safe_http_url(candidate_website_url):
        cand_dom = extract_domain(candidate_website_url)
        if cand_dom in observed_domains and not _is_third_party_domain(cand_dom):
            official_website = normalize_url(candidate_website_url)
            verified_domain = cand_dom
        else:
            notes.append(f"Discarded unverified website URL ({cand_dom}) not supported by credible search results.")

    official_careers = ""
    if careers_candidates:
        careers_candidates.sort(key=lambda x: x[0], reverse=True)
        official_careers = careers_candidates[0][1]
    elif candidate_careers_url and is_safe_http_url(candidate_careers_url):
        cand_dom = extract_domain(candidate_careers_url)
        if (cand_dom == verified_domain or cand_dom in observed_domains) and not _is_third_party_domain(cand_dom):
            official_careers = normalize_url(candidate_careers_url)
        else:
            notes.append(f"Discarded unverified careers URL ({cand_dom}) not supported by search results.")

    # Detect conflicting primary domains among strong name-matching official candidates
    matching_domains = Counter(d for p, _, d in official_candidates if p >= 2)
    conflicting = len(matching_domains) > 1
    if conflicting:
        notes.append(
            f"Multiple candidate official domains detected ({', '.join(sorted(matching_domains))}); manual verification advised."
        )

    if is_mock:
        status: VerificationStatus = "unverified"
        notes.append("[MOCK TEST DATA] Synthetic sources; not externally verified.")
    elif official_website and official_careers and not conflicting:
        status = "verified"
    elif official_website or credible_urls:
        status = "partially_verified"
        if not official_careers:
            notes.append("Official website or credible source found, but official careers page not confirmed.")
    else:
        status = "needs_verification"
        notes.append("Only third-party or unverified sources found.")

    return SourceVerificationResult(
        official_website_url=official_website,
        official_careers_url=official_careers,
        verified_domain=verified_domain,
        institutional_hint=institutional_hints[0] if institutional_hints else "",
        credible_source_urls=credible_urls,
        all_source_urls=all_urls,
        has_official_website=bool(official_website),
        has_official_careers_page=bool(official_careers),
        conflicting_domains_detected=conflicting,
        verification_status=status,
        notes=notes,
    )
