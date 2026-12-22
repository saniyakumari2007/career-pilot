"""Grounded company intelligence extraction via NVIDIA API with anti-fabrication guards."""

from __future__ import annotations

import json
import re

import httpx

from app.database.models import INTERNSHIP_AVAILABILITY_STATUSES, ORGANIZATION_CATEGORIES
from app.services.company_intelligence.company_classifier import classify_organization
from app.services.company_intelligence.schemas import (
    ExtractedCompanyInfo,
    InternshipAvailability,
    OrganizationCategory,
)
from app.services.discovery.http_utils import RateLimiter, extract_domain, retry_with_backoff
from app.services.discovery.schemas import SearchResult
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
)
from app.utils.security import is_safe_http_url, normalize_url, redact_secrets

_SYSTEM_PROMPT = """You are a factual company intelligence analyst for CAREER PILOT.
Extract ONLY facts explicitly stated in the provided search results.
STRICT ANTI-FABRICATION RULES:
1. NEVER invent websites, careers URLs, office locations, products, departments, or internships.
2. If a field is not clearly stated, return "" (or [] for lists, or "unknown" for enums).
3. For website_url, careers_url, and source_urls, ONLY use URLs explicitly present in the inputs.
4. For internship_availability, use:
   - "confirmed_available" ONLY if an active/open internship programme is explicitly stated.
   - "historical_openings" if past internships are mentioned without current active dates.
   - "no_current_opening_found" if careers/jobs pages were checked and no internship is listed.
   - "needs_verification" if internship mention is ambiguous.
   - "unknown" if internships are not mentioned at all.
   NEVER treat missing search results as proof that the organization does not offer internships.
5. Output ONLY valid JSON matching this schema (no markdown fences):
{
  "name": "string",
  "website_url": "string",
  "careers_url": "string",
  "organization_category": "government|research_lab|university|startup|private_company|public_company|nonprofit|other|unknown",
  "primary_products": "string",
  "ai_ml_activities": "string",
  "research_activities": "string",
  "technical_domains": ["string"],
  "relevant_departments": ["string"],
  "locations": ["string"],
  "headquarters_location": "string",
  "recruitment_info": "string",
  "hiring_signals": ["string"],
  "internship_availability": "confirmed_available|no_current_opening_found|historical_openings|unknown|needs_verification",
  "internship_information": "string",
  "source_urls": ["string"],
  "uncertainty_flags": ["string"]
}"""

_DOMAIN_PATTERN = re.compile(
    r"\b(Generative AI|GenAI|Agentic AI|Machine Learning|Deep Learning|NLP|"
    r"Natural Language Processing|Large Language Models|LLMs?|RAG|Computer Vision|"
    r"Robotics|Data Science|Python|Reinforcement Learning)\b",
    re.IGNORECASE,
)

_LOCATION_CANDIDATES = (
    "Noida",
    "Delhi NCR",
    "New Delhi",
    "Delhi",
    "Gurugram",
    "Gurgaon",
    "Bengaluru",
    "Bangalore",
    "Hyderabad",
    "Pune",
    "Mumbai",
    "Chennai",
    "Kolkata",
)


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _validate_provenance_url(
    candidate: str | None,
    observed_urls: set[str],
    observed_domains: set[str],
    label: str,
) -> tuple[str, str | None]:
    """Keep a URL only if it is safe HTTP/HTTPS and traces to observed search hits."""
    raw = (candidate or "").strip()
    if not raw:
        return "", None
    if not is_safe_http_url(raw):
        return "", f"Discarded unsafe {label} URL."
    norm = normalize_url(raw)
    dom = extract_domain(raw)
    if norm in observed_urls or dom in observed_domains:
        return norm, None
    return "", f"Discarded unverified {label} URL ({dom}) not present in search results."


def heuristic_extract_company(
    company_name: str,
    search_results: list[SearchResult],
) -> ExtractedCompanyInfo:
    """Conservative fallback extractor when LLM JSON parsing fails."""
    corpus = "\n".join(
        f"{r.title}\n{r.content}\n{r.raw_content}" for r in search_results
    ).strip()
    urls = [normalize_url(r.url) for r in search_results if is_safe_http_url(r.url)]
    domains_found = sorted({m.group(0) for m in _DOMAIN_PATTERN.finditer(corpus)})
    locs_found = [loc for loc in _LOCATION_CANDIDATES if re.search(rf"\b{re.escape(loc)}\b", corpus, re.I)]
    category, cat_reason = classify_organization(name=company_name, urls=urls, text=corpus)

    lower = corpus.lower()
    if re.search(r"\b(internship|summer research|fellowship).*(apply|open|2027|stipend)\b", lower):
        availability: InternshipAvailability = "needs_verification"
    elif re.search(r"\b(past internship|previous summer|2024|2025)\b", lower) and "intern" in lower:
        availability = "historical_openings"
    else:
        availability = "unknown"

    return ExtractedCompanyInfo(
        name=company_name,
        website_url="",
        careers_url="",
        organization_category=category,
        primary_products="",
        ai_ml_activities="",
        research_activities="",
        technical_domains=domains_found,
        relevant_departments=[],
        locations=locs_found,
        headquarters_location=locs_found[0] if len(locs_found) == 1 else "",
        recruitment_info="",
        hiring_signals=[],
        internship_availability=availability,
        internship_information="",
        source_urls=urls,
        uncertainty_flags=[
            f"Conservative heuristic extraction ({cat_reason}); verify details on official sources."
        ],
        extraction_method="heuristic_fallback",
    )


class NvidiaCompanyExtractor:
    """Extracts structured company intelligence via NVIDIA NIM OpenAI-compatible API."""

    def __init__(
        self,
        api_key: str | None,
        *,
        base_url: str = "https://integrate.api.nvidia.com/v1",
        model: str = "meta/llama-3.3-70b-instruct",
        timeout_sec: float = 30.0,
        max_retries: int = 3,
        min_interval_sec: float = 0.5,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_sec = timeout_sec
        self._max_retries = max_retries
        self._rate_limiter = RateLimiter(min_interval_sec=min_interval_sec)
        self._external_client = http_client

    def extract(
        self,
        company_name: str,
        search_results: list[SearchResult],
    ) -> ExtractedCompanyInfo:
        if not self._api_key:
            raise MissingCredentialError(
                "NVIDIA_API_KEY is not configured. Add it to `.env` or run in explicit mock mode."
            )
        if not search_results:
            return ExtractedCompanyInfo(
                name=company_name,
                internship_availability="unknown",
                uncertainty_flags=["No search results provided for extraction."],
                extraction_method="heuristic_fallback",
            )

        observed_urls = {
            normalize_url(r.url) for r in search_results if is_safe_http_url(r.url)
        }
        observed_domains = {extract_domain(r.url) for r in search_results if r.url}

        snippets = []
        for idx, hit in enumerate(search_results[:8], start=1):
            text = (hit.raw_content or hit.content or "")[:1500]
            snippets.append(f"[{idx}] Title: {hit.title}\nURL: {hit.url}\nContent: {text}")
        user_prompt = f"Target Organization: {company_name}\n\nSearch Results:\n" + "\n\n".join(snippets)

        payload = {
            "model": self._model,
            "temperature": 0.0,
            "max_tokens": 1100,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        endpoint = f"{self._base_url}/chat/completions"

        def _do_request() -> httpx.Response:
            self._rate_limiter.wait()
            if self._external_client is not None:
                response = self._external_client.post(
                    endpoint, headers=headers, json=payload, timeout=self._timeout_sec
                )
            else:
                with httpx.Client(timeout=self._timeout_sec) as client:
                    response = client.post(endpoint, headers=headers, json=payload)
            response.raise_for_status()
            return response

        try:
            resp = retry_with_backoff(_do_request, max_retries=self._max_retries)
            body = resp.json()
            raw_content = body["choices"][0]["message"]["content"]
        except httpx.HTTPStatusError as exc:
            msg = redact_secrets(
                f"NVIDIA API returned HTTP {exc.response.status_code}: {exc.response.text[:250]}",
                (self._api_key,),
            )
            raise DiscoveryClientError(msg) from exc
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            msg = redact_secrets(f"NVIDIA company extraction failed: {exc}", (self._api_key,))
            raise DiscoveryClientError(msg) from exc

        try:
            parsed = json.loads(_strip_code_fences(str(raw_content)))
            if not isinstance(parsed, dict):
                raise ValueError("LLM output was not a JSON object.")
        except (json.JSONDecodeError, ValueError):
            fallback = heuristic_extract_company(company_name, search_results)
            fallback.uncertainty_flags.append(
                "NVIDIA API returned invalid JSON; fell back to heuristic extraction."
            )
            return fallback

        flags: list[str] = [
            str(f).strip() for f in (parsed.get("uncertainty_flags") or []) if str(f).strip()
        ]

        safe_website, web_warn = _validate_provenance_url(
            parsed.get("website_url"), observed_urls, observed_domains, "website"
        )
        if web_warn:
            flags.append(web_warn)

        safe_careers, car_warn = _validate_provenance_url(
            parsed.get("careers_url"), observed_urls, observed_domains, "careers"
        )
        if car_warn:
            flags.append(car_warn)

        valid_sources: list[str] = []
        for raw_src in parsed.get("source_urls") or []:
            s_url, s_warn = _validate_provenance_url(
                str(raw_src), observed_urls, observed_domains, "source"
            )
            if s_url and s_url not in valid_sources:
                valid_sources.append(s_url)
            elif s_warn:
                flags.append(s_warn)
        if not valid_sources:
            valid_sources = sorted(observed_urls)

        raw_cat = str(parsed.get("organization_category") or "unknown").strip().lower()
        llm_cat: OrganizationCategory = (
            raw_cat if raw_cat in ORGANIZATION_CATEGORIES else "unknown"  # type: ignore[assignment]
        )
        corpus_text = "\n".join(f"{r.title} {r.content}" for r in search_results)
        final_cat, _ = classify_organization(
            name=company_name,
            urls=valid_sources,
            text=corpus_text,
            llm_suggestion=llm_cat,
        )

        raw_avail = str(parsed.get("internship_availability") or "unknown").strip().lower()
        availability: InternshipAvailability = (
            raw_avail
            if raw_avail in INTERNSHIP_AVAILABILITY_STATUSES
            else "needs_verification"  # type: ignore[assignment]
        )

        def _str_list(val: object) -> list[str]:
            if not isinstance(val, list):
                return []
            return [str(x).strip() for x in val if str(x).strip()]

        return ExtractedCompanyInfo(
            name=str(parsed.get("name") or company_name).strip() or company_name,
            website_url=safe_website,
            careers_url=safe_careers,
            organization_category=final_cat,
            primary_products=str(parsed.get("primary_products") or "").strip(),
            ai_ml_activities=str(parsed.get("ai_ml_activities") or "").strip(),
            research_activities=str(parsed.get("research_activities") or "").strip(),
            technical_domains=_str_list(parsed.get("technical_domains")),
            relevant_departments=_str_list(parsed.get("relevant_departments")),
            locations=_str_list(parsed.get("locations")),
            headquarters_location=str(parsed.get("headquarters_location") or "").strip(),
            recruitment_info=str(parsed.get("recruitment_info") or "").strip(),
            hiring_signals=_str_list(parsed.get("hiring_signals")),
            internship_availability=availability,
            internship_information=str(parsed.get("internship_information") or "").strip(),
            source_urls=valid_sources,
            uncertainty_flags=list(dict.fromkeys(flags)),
            extraction_method="nvidia_llm",
        )
