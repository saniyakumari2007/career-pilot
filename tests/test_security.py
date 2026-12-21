"""Tests for security utilities: secret redaction, URL normalization, dedup hashing."""

from __future__ import annotations

from app.utils.security import (
    compute_dedup_key,
    is_safe_http_url,
    mask_secret,
    normalize_url,
    redact_secrets,
)


def test_mask_secret() -> None:
    assert mask_secret(None) == "Not configured"
    assert mask_secret("short") == "****"
    assert mask_secret("nvapi-abcdefgh1234") == "nvap...1234"


def test_redact_secrets_strips_known_patterns() -> None:
    raw = (
        "Calling NVIDIA with nvapi-secretKEY999999 and Groq gsk_abc123456789, "
        "Authorization: Bearer tok_superlongvalue123, api_key=my_hidden_val_99, "
        "custom=CUSTOMSECRETVALUE"
    )
    cleaned = redact_secrets(raw, extra_secrets=("CUSTOMSECRETVALUE",))
    assert "nvapi-secretKEY999999" not in cleaned
    assert "gsk_abc123456789" not in cleaned
    assert "tok_superlongvalue123" not in cleaned
    assert "my_hidden_val_99" not in cleaned
    assert "CUSTOMSECRETVALUE" not in cleaned
    assert cleaned.count("[REDACTED]") >= 5


def test_normalize_url_and_dedup_key() -> None:
    a = normalize_url("https://Careers.Example.com/jobs/123/?utm_source=x&role=ai")
    b = normalize_url("https://careers.example.com/jobs/123?role=ai&utm_campaign=y")
    assert a == b == "https://careers.example.com/jobs/123?role=ai"
    assert compute_dedup_key("Acme", "AI Intern", a) == compute_dedup_key(" acme ", "ai intern", b)


def test_is_safe_http_url() -> None:
    assert is_safe_http_url("https://github.com/saniyakumari2007") is True
    assert is_safe_http_url("http://example.org/careers") is True
    assert is_safe_http_url("javascript:alert(1)") is False
    assert is_safe_http_url("file:///etc/passwd") is False
    assert is_safe_http_url("") is False
