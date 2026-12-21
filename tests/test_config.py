"""Tests for environment configuration and safe secret masking."""

from __future__ import annotations

from app.config.defaults import DEFAULT_USER_PROFILE
from app.config.settings import Settings


def test_settings_defaults_are_safe() -> None:
    cfg = Settings(_env_file=None)
    assert cfg.outbound_actions_enabled is False
    assert cfg.require_approval_for_email is True
    assert cfg.require_approval_for_linkedin is True
    assert cfg.require_approval_for_applications is True
    assert cfg.require_approval_for_resume_edits is True
    assert cfg.is_sqlite is True


def test_safe_summary_masks_secrets_and_postgres_password() -> None:
    cfg = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://admin:supersecretpw@db.example.com:5432/career_pilot",
        nvidia_api_key="nvapi-1234567890abcdefXYZ",
        groq_api_key="gsk_1234567890abcdef",
    )
    summary = cfg.safe_summary()
    assert "supersecretpw" not in str(summary["database_target"])
    assert "****@db.example.com" in str(summary["database_target"])
    assert "1234567890abcdefXYZ" not in str(summary["nvidia_api_key"])
    assert "1234567890abcdef" not in str(summary["groq_api_key"])


def test_default_profile_matches_specification() -> None:
    assert DEFAULT_USER_PROFILE["university"] == "VIT-AP University"
    assert DEFAULT_USER_PROFILE["cgpa"] == 9.0
    assert DEFAULT_USER_PROFILE["target_window"] == "May–June 2027"
    assert DEFAULT_USER_PROFILE["location_priorities"][0] == "Noida"
    assert DEFAULT_USER_PROFILE["location_priorities"][1] == "Delhi NCR"
    assert "GENESIS" in DEFAULT_USER_PROFILE["flagship_project"]
