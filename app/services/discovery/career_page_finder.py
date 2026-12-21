"""Official company, government, and academic career-page discovery & classification."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app.services.discovery.http_utils import extract_domain, is_restricted_domain
from app.services.discovery.schemas import CareerPageCandidate, SearchResult
from app.services.discovery.tavily_client import TavilySearchClient
from app.utils.security import is_safe_http_url

_GOV_RESEARCH_MARKERS = (
    ".gov.in",
    ".nic.in",
    ".res.in",
    "drdo",
    "isro",
    "csir",
    "aicte",
    "meity",
    "dst.gov",
    "niti.gov",
)

_ACADEMIC_MARKERS = (
    ".ac.in",
    ".edu.in",
    ".edu",
    "iit",
    "iiit",
    "nit",
    "iisc",
)

_VERIFIED_PORTAL_DOMAINS = (
    "internshala.com",
    "unstop.com",
    "wellfound.com",
    "greenhouse.io",
    "lever.co",
    "myworkdayjobs.com",
    "ashbyhq.com",
    "smartrecruiters.com",
    "icims.com",
    "careers.google.com",
    "jobs.careers.microsoft.com",
    "amazon.jobs",
)

_CAREER_PATH_PATTERN = re.compile(
    r"/(careers?|jobs?|internships?|opportunities?|research|fellowships?|summer[-_]intern|join[-_]us)",
    re.IGNORECASE,
)

_AGGREGATOR_NOISE_DOMAINS = (
    "reddit.com",
    "quora.com",
    "medium.com",
    "youtube.com",
    "pinterest.com",
    "geeksforgeeks.org",
    "tutorialspoint.com",
)


def _guess_org_name_from_domain(domain: str) -> str:
    if not domain:
        return "Unknown"
    base = domain.split(".")[0]
    cleaned = re.sub(r"[-_]+", " ", base).strip()
    return cleaned.title() if cleaned else "Unknown"


def classify_career_source(url: str, title: str = "") -> CareerPageCandidate | None:
    """Classify a URL by institutional authority and official career-page likelihood."""
    if not is_safe_http_url(url) or is_restricted_domain(url):
        return None
    domain = extract_domain(url)
    path = urlparse(url).path.lower()

    if any(domain == d or domain.endswith(f".{d}") for d in _AGGREGATOR_NOISE_DOMAINS):
        return CareerPageCandidate(
            url=url,
            domain=domain,
            organization_name=_guess_org_name_from_domain(domain),
            category="third_party_other",
            is_official=False,
            reason="Community or tutorial site; not an official application source.",
        )

    if any(marker in domain for marker in _GOV_RESEARCH_MARKERS):
        return CareerPageCandidate(
            url=url,
            domain=domain,
            organization_name=_guess_org_name_from_domain(domain),
            category="government_research",
            is_official=True,
            reason="Government or national research institution domain.",
        )

    if any(marker in domain for marker in _ACADEMIC_MARKERS):
        return CareerPageCandidate(
            url=url,
            domain=domain,
            organization_name=_guess_org_name_from_domain(domain),
            category="academic_institution",
            is_official=True,
            reason="Recognized academic / research institution domain.",
        )

    if any(domain == d or domain.endswith(f".{d}") for d in _VERIFIED_PORTAL_DOMAINS):
        is_ats = domain not in ("internshala.com", "unstop.com", "wellfound.com")
        return CareerPageCandidate(
            url=url,
            domain=domain,
            organization_name=_guess_org_name_from_domain(domain),
            category="official_company" if is_ats else "verified_portal",
            is_official=is_ats,
            reason="Official ATS career host." if is_ats else "Verified internship portal.",
        )

    has_career_path = bool(_CAREER_PATH_PATTERN.search(path))
    has_career_subdomain = domain.startswith(("careers.", "jobs.", "internships."))
    has_official_hint = bool(re.search(r"\b(official|careers?|internship programme|summer research)\b", title, re.I))

    if has_career_path or has_career_subdomain or has_official_hint:
        return CareerPageCandidate(
            url=url,
            domain=domain,
            organization_name=_guess_org_name_from_domain(domain),
            category="official_company",
            is_official=True,
            reason="Matches official careers/jobs/internships URL or subdomain pattern.",
        )

    return CareerPageCandidate(
        url=url,
        domain=domain,
        organization_name=_guess_org_name_from_domain(domain),
        category="third_party_other",
        is_official=False,
        reason="Third-party or non-careers page; requires manual verification.",
    )


def discover_company_career_pages(
    company_name: str,
    tavily_client: TavilySearchClient,
    *,
    max_results: int = 5,
) -> list[CareerPageCandidate]:
    """Use Tavily to locate official career/internship pages for a target company."""
    query = f'"{company_name}" official careers internship AI ML India'
    hits: list[SearchResult] = tavily_client.search(
        query,
        max_results=max_results,
        search_depth="basic",
        exclude_domains=["linkedin.com", "instagram.com", "facebook.com"],
    )
    candidates: list[CareerPageCandidate] = []
    seen_urls: set[str] = set()
    for hit in hits:
        if hit.url in seen_urls:
            continue
        seen_urls.add(hit.url)
        classified = classify_career_source(hit.url, hit.title)
        if classified is None:
            continue
        if classified.organization_name == "Unknown" or not classified.is_official:
            candidates.append(classified)
        else:
            candidates.append(classified.model_copy(update={"organization_name": company_name}))
    # Prioritize official pages first
    candidates.sort(key=lambda c: (not c.is_official, c.category != "official_company"))
    return candidates
