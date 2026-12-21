"""Tavily Search REST API client with rate limiting, bounded retries, and secret safety."""

from __future__ import annotations

from typing import Literal

import httpx

from app.services.discovery.http_utils import (
    RateLimiter,
    is_restricted_domain,
    retry_with_backoff,
)
from app.services.discovery.schemas import SearchResult
from app.utils.security import is_safe_http_url, redact_secrets

TAVILY_SEARCH_URL = "https://api.tavily.com/search"


class DiscoveryClientError(RuntimeError):
    """Raised when an external discovery API fails or lacks credentials."""


class MissingCredentialError(DiscoveryClientError):
    """Raised when a required live API key is not configured."""


class TavilySearchClient:
    """Thin, testable REST client for Tavily Search API."""

    def __init__(
        self,
        api_key: str | None,
        *,
        timeout_sec: float = 20.0,
        max_retries: int = 3,
        min_interval_sec: float = 0.5,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self._timeout_sec = timeout_sec
        self._max_retries = max_retries
        self._rate_limiter = RateLimiter(min_interval_sec=min_interval_sec)
        self._external_client = http_client

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        search_depth: Literal["basic", "advanced"] = "advanced",
        include_raw_content: bool = False,
        include_domains: list[str] | None = None,
        exclude_domains: list[str] | None = None,
    ) -> list[SearchResult]:
        if not self._api_key:
            raise MissingCredentialError(
                "TAVILY_API_KEY is not configured. Add it to `.env` or run in explicit mock mode."
            )

        payload: dict[str, object] = {
            "api_key": self._api_key,
            "query": query,
            "search_depth": search_depth,
            "max_results": max(1, min(int(max_results), 20)),
            "include_raw_content": include_raw_content,
        }
        if include_domains:
            payload["include_domains"] = include_domains
        if exclude_domains:
            payload["exclude_domains"] = exclude_domains

        def _do_request() -> httpx.Response:
            self._rate_limiter.wait()
            if self._external_client is not None:
                response = self._external_client.post(
                    TAVILY_SEARCH_URL,
                    json=payload,
                    timeout=self._timeout_sec,
                )
            else:
                with httpx.Client(timeout=self._timeout_sec) as client:
                    response = client.post(TAVILY_SEARCH_URL, json=payload)
            response.raise_for_status()
            return response

        try:
            resp = retry_with_backoff(_do_request, max_retries=self._max_retries)
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            msg = redact_secrets(
                f"Tavily API returned HTTP {exc.response.status_code}: {exc.response.text[:250]}",
                (self._api_key,),
            )
            raise DiscoveryClientError(msg) from exc
        except (httpx.HTTPError, ValueError) as exc:
            msg = redact_secrets(f"Tavily search request failed: {exc}", (self._api_key,))
            raise DiscoveryClientError(msg) from exc

        results: list[SearchResult] = []
        for item in data.get("results", []):
            url = str(item.get("url") or "").strip()
            if not is_safe_http_url(url):
                continue
            # Never ingest direct restricted social-media profile pages.
            if is_restricted_domain(url):
                continue
            results.append(
                SearchResult(
                    title=str(item.get("title") or "").strip(),
                    url=url,
                    content=str(item.get("content") or "").strip(),
                    raw_content=str(item.get("raw_content") or "").strip(),
                    published_date=item.get("published_date"),
                    score=float(item.get("score") or 0.0),
                    source_provider="tavily",
                    is_mock=False,
                )
            )
        return results
