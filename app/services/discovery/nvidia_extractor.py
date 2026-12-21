"""Opportunity information extraction using NVIDIA API (OpenAI-compatible endpoint).

Includes strict anti-fabrication rules, URL provenance verification, rate limiting,
bounded retries, secret redaction, and conservative fallback parsing.
"""

from __future__ import annotations

import json
import re
from datetime import date

import httpx

from app.services.discovery.http_utils import (
    RateLimiter,
    extract_domain,
    retry_with_backoff,
)
from app.services.discovery.schemas import ExtractedOpportunity, SearchResult
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
)
from app.utils.security import is_safe_http_url, redact_secrets

_SYSTEM_PROMPT = """You are a precise internship data extractor for CAREER PILOT.
Extract ONLY facts explicitly stated in the provided search result text.
STRICT RULES:
1. NEVER fabricate opportunities, URLs, stipends, deadlines, durations, locations, or eligibility.
2. If a field is missing or unclear in the source text, return null (or empty string/list).
3. If the page is NOT an internship, fellowship, or summer research programme, set "is_internship": false.
4. For "official_apply_url", ONLY copy a URL explicitly present in the source URL or text.
5. Output ONLY valid JSON matching this exact schema (no markdown fences):
{
  "is_internship": true,
  "company_name": "string",
  "position": "string",
  "description": "concise factual summary",
  "official_apply_url": "string or null",
  "deadline": "YYYY-MM-DD or null",
  "duration": "string or null",
  "stipend": "string or null",
  "is_paid": true | false | null,
  "location": "string or null",
  "work_mode": "Remote" | "Hybrid" | "Onsite" | "Unknown",
  "eligibility_text": "exact stated eligibility or empty string",
  "required_skills": ["string"],
  "start_window_hint": "string or null",
  "uncertainty_flags": ["string"]
}"""

_SKILL_PATTERN = re.compile(
    r"\b(python|pytorch|tensorflow|langchain|langgraph|llm|llms|rag|nlp|"
    r"generative ai|genai|agentic ai|machine learning|deep learning|sql|"
    r"fastapi|docker|git|transformers|huggingface|opencv|scikit-learn)\b",
    re.IGNORECASE,
)


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_iso_date(value: object) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _validate_extracted_url(candidate_url: str | None, source: SearchResult) -> tuple[str | None, list[str]]:
    """Reject hallucinated URLs not present in the source URL/domain or text."""
    if not candidate_url:
        return None, []
    url = candidate_url.strip()
    if not is_safe_http_url(url):
        return None, ["Discarded unsafe extracted application URL."]

    if url == source.url:
        return url, []

    source_domain = extract_domain(source.url)
    cand_domain = extract_domain(url)
    corpus = f"{source.content}\n{source.raw_content}"
    if cand_domain == source_domain or url in corpus:
        return url, []

    return None, [
        f"Discarded unverified apply URL ({cand_domain}) not matching source domain or text."
    ]


def heuristic_extract_opportunity(source: SearchResult) -> ExtractedOpportunity:
    """Conservative regex fallback used when LLM JSON parsing fails."""
    text = f"{source.title}\n{source.content}\n{source.raw_content}".strip()
    lower = text.lower()
    is_intern = bool(re.search(r"\b(intern|internship|fellowship|summer research)\b", lower))

    skills = sorted({m.group(0).strip() for m in _SKILL_PATTERN.finditer(text)})
    work_mode = "Unknown"
    if re.search(r"\bremote\b", lower):
        work_mode = "Remote"
    elif re.search(r"\bhybrid\b", lower):
        work_mode = "Hybrid"
    elif re.search(r"\b(on-?site|in[- ]office)\b", lower):
        work_mode = "Onsite"

    location = None
    for city in ("Noida", "Delhi NCR", "New Delhi", "Delhi", "Gurugram", "Bengaluru", "Hyderabad", "Pune", "Remote"):
        if re.search(rf"\b{re.escape(city)}\b", text, re.I):
            location = city
            break

    stipend_match = re.search(r"(?:₹|rs\.?|inr)\s?[\d,]+(?:\s*(?:/month|per month|pm|monthly))?", text, re.I)
    stipend = stipend_match.group(0).strip() if stipend_match else None
    is_paid: bool | None = True if stipend else (False if re.search(r"\bunpaid\b", lower) else None)

    duration_match = re.search(r"\b(\d+\s*(?:months?|weeks?)|two\s*months?)\b", text, re.I)
    duration = duration_match.group(1) if duration_match else None

    flags = ["Extracted via conservative heuristic fallback; verify all details on source page."]
    if not stipend:
        flags.append("Stipend not stated.")
    flags.append("Deadline requires manual verification.")

    domain_guess = extract_domain(source.url).split(".")[0].replace("-", " ").title() or "Unknown"

    return ExtractedOpportunity(
        is_internship=is_intern,
        company_name=domain_guess,
        position=source.title[:200] or "Internship Opportunity",
        description=source.content[:1000],
        official_apply_url=source.url if is_safe_http_url(source.url) else None,
        source_url=source.url,
        deadline=None,
        duration=duration,
        stipend=stipend,
        is_paid=is_paid,
        location=location,
        work_mode=work_mode,  # type: ignore[arg-type]
        eligibility_text="",
        required_skills=skills,
        start_window_hint=None,
        uncertainty_flags=flags,
        extraction_method="heuristic_fallback",
    )


class NvidiaOpportunityExtractor:
    """Extracts structured internship fields via NVIDIA NIM OpenAI-compatible API."""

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

    def extract(self, source: SearchResult) -> ExtractedOpportunity:
        if not self._api_key:
            raise MissingCredentialError(
                "NVIDIA_API_KEY is not configured. Add it to `.env` or run in explicit mock mode."
            )

        excerpt = (source.raw_content or source.content or "")[:6000]
        user_prompt = (
            f"Source URL: {source.url}\n"
            f"Title: {source.title}\n"
            f"Published Date: {source.published_date or 'Unknown'}\n"
            f"Content:\n{excerpt}"
        )
        payload = {
            "model": self._model,
            "temperature": 0.0,
            "max_tokens": 900,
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
            msg = redact_secrets(f"NVIDIA extraction request failed: {exc}", (self._api_key,))
            raise DiscoveryClientError(msg) from exc

        try:
            parsed = json.loads(_strip_code_fences(str(raw_content)))
            if not isinstance(parsed, dict):
                raise ValueError("LLM output was not a JSON object.")
        except (json.JSONDecodeError, ValueError):
            fallback = heuristic_extract_opportunity(source)
            fallback.uncertainty_flags.append(
                "NVIDIA API returned invalid JSON; fell back to heuristic extraction."
            )
            return fallback

        raw_apply_url = parsed.get("official_apply_url")
        safe_apply_url, url_flags = _validate_extracted_url(
            str(raw_apply_url) if raw_apply_url else None, source
        )
        uncertainty_flags = [
            str(f) for f in (parsed.get("uncertainty_flags") or []) if str(f).strip()
        ]
        uncertainty_flags.extend(url_flags)

        deadline = _parse_iso_date(parsed.get("deadline"))
        if parsed.get("deadline") and deadline is None:
            uncertainty_flags.append(
                f"Unparseable deadline value discarded: {str(parsed.get('deadline'))[:40]}"
            )

        stipend_val = str(parsed["stipend"]).strip() if parsed.get("stipend") else None
        if not stipend_val:
            uncertainty_flags.append("Stipend not stated in source.")
        if deadline is None:
            uncertainty_flags.append("Deadline not stated in source.")

        raw_mode = str(parsed.get("work_mode") or "Unknown").strip().title()
        work_mode = raw_mode if raw_mode in ("Remote", "Hybrid", "Onsite") else "Unknown"

        skills = [
            str(s).strip() for s in (parsed.get("required_skills") or []) if str(s).strip()
        ]
        is_paid = parsed.get("is_paid")
        if not isinstance(is_paid, bool):
            is_paid = None

        return ExtractedOpportunity(
            is_internship=bool(parsed.get("is_internship", True)),
            company_name=str(parsed.get("company_name") or "Unknown").strip(),
            position=str(parsed.get("position") or source.title or "Unknown").strip(),
            description=str(parsed.get("description") or "").strip(),
            official_apply_url=safe_apply_url or (source.url if is_safe_http_url(source.url) else None),
            source_url=source.url,
            deadline=deadline,
            duration=str(parsed["duration"]).strip() if parsed.get("duration") else None,
            stipend=stipend_val,
            is_paid=is_paid,
            location=str(parsed["location"]).strip() if parsed.get("location") else None,
            work_mode=work_mode,  # type: ignore[arg-type]
            eligibility_text=str(parsed.get("eligibility_text") or "").strip(),
            required_skills=skills,
            start_window_hint=(
                str(parsed["start_window_hint"]).strip()
                if parsed.get("start_window_hint")
                else None
            ),
            uncertainty_flags=uncertainty_flags,
            extraction_method="nvidia_llm",
        )
