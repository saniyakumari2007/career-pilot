"""Rate limiting, bounded retries, access-restriction checks, and robots.txt handling."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import TypeVar
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

T = TypeVar("T")

# Domains whose ToS prohibit automated scraping or direct page fetching.
RESTRICTED_FETCH_DOMAINS: frozenset[str] = frozenset(
    {
        "linkedin.com",
        "www.linkedin.com",
        "instagram.com",
        "www.instagram.com",
        "facebook.com",
        "www.facebook.com",
        "x.com",
        "twitter.com",
    }
)

RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})

USER_AGENT = "CAREER-PILOT/0.2 (+personal-research-assistant)"


class RateLimiter:
    """Thread-safe minimum-interval rate limiter."""

    def __init__(self, min_interval_sec: float = 0.5) -> None:
        self._min_interval = max(0.0, float(min_interval_sec))
        self._lock = threading.Lock()
        self._last_call = 0.0

    def wait(self) -> None:
        if self._min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_call
            if elapsed < self._min_interval:
                time.sleep(self._min_interval - elapsed)
            self._last_call = time.monotonic()


def retry_with_backoff(
    fn: Callable[[], T],
    *,
    max_retries: int = 3,
    base_delay_sec: float = 0.5,
    max_delay_sec: float = 8.0,
    retryable_exceptions: tuple[type[BaseException], ...] = (
        httpx.TimeoutException,
        httpx.TransportError,
    ),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """Execute `fn` with bounded exponential backoff retries."""
    attempts = max(1, int(max_retries) + 1)
    last_exc: BaseException | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except retryable_exceptions as exc:
            last_exc = exc
            if attempt >= attempts - 1:
                break
            delay = min(max_delay_sec, base_delay_sec * (2**attempt))
            sleep_fn(delay)
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            if exc.response.status_code not in RETRYABLE_STATUS_CODES or attempt >= attempts - 1:
                raise
            retry_after = exc.response.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                delay = min(max_delay_sec, float(retry_after))
            else:
                delay = min(max_delay_sec, base_delay_sec * (2**attempt))
            sleep_fn(delay)
    assert last_exc is not None
    raise last_exc


def extract_domain(url: str) -> str:
    """Return normalized lowercase hostname without leading 'www.'."""
    parsed = urlparse((url or "").strip())
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def is_restricted_domain(url: str) -> bool:
    """Return True if direct automated fetching of this domain is disallowed by policy."""
    host = extract_domain(url)
    return any(
        host == restricted or host.endswith(f".{restricted}")
        for restricted in RESTRICTED_FETCH_DOMAINS
    )


class RobotsPolicyChecker:
    """Simple cached robots.txt checker to avoid disallowed fetches."""

    def __init__(self, timeout_sec: float = 5.0) -> None:
        self._timeout = timeout_sec
        self._cache: dict[str, RobotFileParser | None] = {}

    def is_allowed(self, url: str, user_agent: str = USER_AGENT) -> bool:
        if is_restricted_domain(url):
            return False
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._cache:
            parser = RobotFileParser()
            robots_url = f"{origin}/robots.txt"
            try:
                resp = httpx.get(
                    robots_url,
                    timeout=self._timeout,
                    headers={"User-Agent": user_agent},
                    follow_redirects=True,
                )
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                    self._cache[origin] = parser
                elif resp.status_code in (401, 403):
                    # Respect restricted access defensively.
                    return False
                else:
                    self._cache[origin] = None
            except httpx.HTTPError:
                self._cache[origin] = None

        cached = self._cache.get(origin)
        if cached is None:
            return True
        return cached.can_fetch(user_agent, url)
