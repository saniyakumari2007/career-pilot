"""Security utilities: secret redaction, hashing, and safe URL normalization."""

from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Patterns matching common secret formats so credentials never leak into logs.
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(nvapi-[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(gsk_[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(tvly-[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"),
    re.compile(r"(sk-[A-Za-z0-9_\-]{16,})"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{10,}", re.IGNORECASE),
    re.compile(
        r"((?:api[_-]?key|token|secret|password|client_secret)\s*[:=]\s*['\"]?)([^'\"\s,;]{6,})",
        re.IGNORECASE,
    ),
)

_TRACKING_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "gclid",
        "fbclid",
        "ref",
        "source",
    }
)


def mask_secret(value: str | None) -> str:
    """Return a masked representation safe for UI display and logs."""
    if not value:
        return "Not configured"
    cleaned = value.strip()
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:4]}...{cleaned[-4:]}"


def redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Scrub likely API keys, bearer tokens, and explicit secret values from text."""
    if not text:
        return text
    result = text
    for secret in extra_secrets:
        if secret and len(secret) >= 6:
            result = result.replace(secret, "[REDACTED]")
    for idx, pattern in enumerate(_SECRET_PATTERNS):
        if idx >= 5:
            result = pattern.sub(r"\1[REDACTED]", result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


def normalize_url(url: str | None) -> str:
    """Normalize a URL for deterministic deduplication (strip tracking params & trailing slash)."""
    if not url:
        return ""
    raw = url.strip()
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        return raw.lower().rstrip("/")
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query_pairs.sort()
    path = parsed.path.rstrip("/") or "/"
    normalized = urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            urlencode(query_pairs),
            "",
        )
    )
    return normalized


def is_safe_http_url(url: str | None) -> bool:
    """Validate that a user-facing external link uses http or https."""
    if not url:
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def compute_dedup_key(*parts: Any) -> str:
    """Generate a stable SHA-256 deduplication key from normalized text parts."""
    canonical = "|".join(str(p or "").strip().lower() for p in parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
