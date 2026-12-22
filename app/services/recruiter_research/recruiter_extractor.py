"""Grounded recruiter & professional contact extraction via NVIDIA API.

Strict anti-fabrication & privacy guarantees:
- NEVER guesses or generates email addresses from naming patterns.
- NEVER retains private phone numbers or home addresses.
- Discards any `public_profile_url` not literally observed in permitted search hits.
- Permits recording a LinkedIn profile URL ONLY when it appears in a permitted
  search snippet, without ever fetching or scraping LinkedIn.
"""

from __future__ import annotations

import json
import re

import httpx

from app.services.discovery.http_utils import RateLimiter, extract_domain, retry_with_backoff
from app.services.discovery.schemas import SearchResult
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
)
from app.services.recruiter_research.schemas import ExtractedRecruiterContact
from app.utils.security import is_safe_http_url, normalize_url, redact_secrets

_SYSTEM_PROMPT = """You are a factual professional-contact extractor for CAREER PILOT.
Extract ONLY publicly stated professional contacts (recruiters, talent acquisition,
university hiring coordinators, engineering managers, AI/ML leads, researchers)
from the provided permitted search results.

STRICT PRIVACY & ANTI-FABRICATION RULES:
1. NEVER invent names, roles, companies, emails, or profile URLs.
2. NEVER guess or construct email addresses from name patterns.
3. Only include `public_email` if that exact email address appears verbatim in the text.
4. NEVER include personal phone numbers, home addresses, or private details.
5. If `is_outdated_bio` is true (e.g. "formerly at", "ex-", past speaker), mark it true.
6. Output ONLY valid JSON matching this schema (no markdown fences):
{
  "contacts": [
    {
      "name": "string",
      "role": "string",
      "company_name": "string",
      "department_or_team": "string",
      "technical_specialization": ["string"],
      "public_profile_url": "string or empty",
      "public_email": "verbatim email from text or empty",
      "source_url": "exact URL from input",
      "evidence_excerpt": "short verbatim quote",
      "has_current_employment_signal": true | false,
      "is_outdated_bio": true | false,
      "conflicting_company_detected": true | false,
      "uncertainty_flags": ["string"]
    }
  ]
}"""

_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _validate_verbatim_email(candidate_email: str, full_corpus: str) -> tuple[str, str | None]:
    raw = (candidate_email or "").strip()
    if not raw:
        return "", None
    if not _EMAIL_PATTERN.fullmatch(raw):
        return "", "Discarded malformed email address."
    if raw.lower() in full_corpus.lower():
        return raw, None
    return "", "Discarded unverified/guessed email not explicitly present in source text."


def _validate_profile_url(
    candidate_url: str,
    observed_urls: set[str],
    full_corpus: str,
) -> tuple[str, str | None]:
    raw = (candidate_url or "").strip()
    if not raw:
        return "", None
    if not is_safe_http_url(raw):
        return "", "Discarded unsafe profile URL."
    norm = normalize_url(raw)
    if norm in observed_urls or raw in full_corpus or norm in full_corpus:
        return norm, None
    return "", f"Discarded unverified profile URL ({extract_domain(raw)}) not found in search results."


def _validate_source_url(
    candidate_url: str,
    observed_urls: set[str],
    fallback_url: str,
) -> str:
    raw = (candidate_url or "").strip()
    if raw and is_safe_http_url(raw):
        norm = normalize_url(raw)
        if norm in observed_urls:
            return norm
    return fallback_url


def heuristic_extract_contacts(
    company_name: str,
    search_results: list[SearchResult],
) -> list[ExtractedRecruiterContact]:
    """Conservative fallback when LLM JSON parsing fails (returns empty unless clear role+name pattern)."""
    contacts: list[ExtractedRecruiterContact] = []
    role_line = re.compile(
        r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\s*[-–,|:]\s*"
        r"((?:Technical Recruiter|Talent Acquisition|University Hiring|Engineering Manager|AI/?ML Lead|Research Scientist)[^.\n]{0,60})"
    )
    for hit in search_results:
        text = f"{hit.title}\n{hit.content}\n{hit.raw_content}"
        for match in role_line.finditer(text):
            name = match.group(1).strip()
            role = match.group(2).strip()
            contacts.append(
                ExtractedRecruiterContact(
                    name=name,
                    role=role,
                    company_name=company_name,
                    source_url=normalize_url(hit.url) if is_safe_http_url(hit.url) else "",
                    evidence_excerpt=match.group(0)[:200],
                    uncertainty_flags=["Extracted via conservative heuristic fallback; verify manually."],
                    extraction_method="heuristic_fallback",
                )
            )
    return contacts


class NvidiaRecruiterExtractor:
    """Extracts grounded public professional contacts via NVIDIA NIM OpenAI-compatible API."""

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
    ) -> list[ExtractedRecruiterContact]:
        if not self._api_key:
            raise MissingCredentialError(
                "NVIDIA_API_KEY is not configured. Add it to `.env` or run in explicit mock mode."
            )
        if not search_results:
            return []

        observed_urls = {
            normalize_url(r.url) for r in search_results if is_safe_http_url(r.url)
        }
        full_corpus = "\n".join(
            f"{r.url}\n{r.title}\n{r.content}\n{r.raw_content}" for r in search_results
        )
        default_source = next(iter(observed_urls), "")

        snippets = []
        for idx, hit in enumerate(search_results[:8], start=1):
            text = (hit.raw_content or hit.content or "")[:1500]
            snippets.append(f"[{idx}] Title: {hit.title}\nURL: {hit.url}\nContent: {text}")
        user_prompt = (
            f"Target Organization: {company_name}\n\nPermitted Search Results:\n"
            + "\n\n".join(snippets)
        )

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
            msg = redact_secrets(f"NVIDIA recruiter extraction failed: {exc}", (self._api_key,))
            raise DiscoveryClientError(msg) from exc

        try:
            parsed = json.loads(_strip_code_fences(str(raw_content)))
            if not isinstance(parsed, dict) or not isinstance(parsed.get("contacts"), list):
                raise ValueError("LLM output missing 'contacts' list.")
        except (json.JSONDecodeError, ValueError):
            return heuristic_extract_contacts(company_name, search_results)

        extracted: list[ExtractedRecruiterContact] = []
        for item in parsed["contacts"]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue

            flags = [
                str(f).strip()
                for f in (item.get("uncertainty_flags") or [])
                if str(f).strip()
            ]
            safe_email, email_warn = _validate_verbatim_email(
                str(item.get("public_email") or ""), full_corpus
            )
            if email_warn:
                flags.append(email_warn)

            safe_profile, prof_warn = _validate_profile_url(
                str(item.get("public_profile_url") or ""), observed_urls, full_corpus
            )
            if prof_warn:
                flags.append(prof_warn)

            safe_source = _validate_source_url(
                str(item.get("source_url") or ""), observed_urls, default_source
            )
            specs = [
                str(s).strip()
                for s in (item.get("technical_specialization") or [])
                if str(s).strip()
            ]

            extracted.append(
                ExtractedRecruiterContact(
                    name=name,
                    role=str(item.get("role") or "").strip(),
                    company_name=str(item.get("company_name") or company_name).strip(),
                    department_or_team=str(item.get("department_or_team") or "").strip(),
                    technical_specialization=specs,
                    public_profile_url=safe_profile,
                    public_email=safe_email,
                    source_url=safe_source,
                    evidence_excerpt=str(item.get("evidence_excerpt") or "").strip()[:300],
                    has_current_employment_signal=bool(item.get("has_current_employment_signal", False)),
                    is_outdated_bio=bool(item.get("is_outdated_bio", False)),
                    conflicting_company_detected=bool(item.get("conflicting_company_detected", False)),
                    uncertainty_flags=list(dict.fromkeys(flags)),
                    extraction_method="nvidia_llm",
                )
            )
        return extracted
