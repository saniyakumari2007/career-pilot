"""URL normalization and duplicate / near-duplicate detection for opportunities."""

from __future__ import annotations

import re

from app.services.discovery.http_utils import extract_domain
from app.utils.security import compute_dedup_key, normalize_url

_GENERIC_TITLE_NOISE = re.compile(
    r"\b(apply|now|hiring|urgent|opening|openings|2026|2027|remote|hybrid|india|noida|delhi)\b",
    re.IGNORECASE,
)


def canonicalize_opportunity_url(url: str | None) -> str:
    """Normalize an opportunity URL stripping tracking params and fragments."""
    return normalize_url(url)


def normalize_token_text(value: str | None) -> str:
    """Collapse punctuation and whitespace for deterministic comparison."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (value or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def build_opportunity_dedup_key(
    company_name: str,
    position: str,
    official_apply_url: str | None = None,
    source_url: str | None = None,
) -> str:
    """Compute a stable SHA-256 deduplication key.

    Uses normalized `company_name + position + domain` when URL exists, falling back
    to canonical URL so tracking-param variants resolve to the exact same key.
    """
    chosen_url = canonicalize_opportunity_url(official_apply_url or source_url)
    domain = extract_domain(chosen_url) if chosen_url else ""
    norm_company = normalize_token_text(company_name)
    norm_pos = normalize_token_text(_GENERIC_TITLE_NOISE.sub("", position))
    if norm_company and norm_company != "unknown" and norm_pos:
        return compute_dedup_key(norm_company, norm_pos, domain or chosen_url)
    return compute_dedup_key(chosen_url or f"{norm_company}:{norm_pos}")


def token_jaccard_similarity(text_a: str, text_b: str) -> float:
    """Compute Jaccard similarity over normalized word tokens."""
    tokens_a = set(normalize_token_text(text_a).split())
    tokens_b = set(normalize_token_text(text_b).split())
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def is_probable_duplicate(
    *,
    company_a: str,
    position_a: str,
    url_a: str,
    company_b: str,
    position_b: str,
    url_b: str,
    title_similarity_threshold: float = 0.8,
) -> bool:
    """Detect exact URL matches or very similar role titles at the same company."""
    canon_a = canonicalize_opportunity_url(url_a)
    canon_b = canonicalize_opportunity_url(url_b)
    if canon_a and canon_b and canon_a == canon_b:
        return True

    norm_ca = normalize_token_text(company_a)
    norm_cb = normalize_token_text(company_b)
    if norm_ca and norm_cb and norm_ca == norm_cb and norm_ca != "unknown":
        clean_a = normalize_token_text(_GENERIC_TITLE_NOISE.sub("", position_a)) or position_a
        clean_b = normalize_token_text(_GENERIC_TITLE_NOISE.sub("", position_b)) or position_b
        sim = token_jaccard_similarity(clean_a, clean_b)
        if sim >= title_similarity_threshold:
            return True
    return False
