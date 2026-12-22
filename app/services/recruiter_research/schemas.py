"""Structured Pydantic v2 models for the Recruiter Research Agent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

VerificationStatus = Literal[
    "verified",
    "partially_verified",
    "needs_verification",
    "unverified",
]

RecruiterRoleCategory = Literal[
    "technical_recruiter",
    "talent_acquisition",
    "hr_professional",
    "university_coordinator",
    "engineering_manager",
    "ai_ml_lead",
    "researcher",
    "other",
    "unknown",
]


class ExtractedRecruiterContact(BaseModel):
    """Grounded public professional contact extracted from permitted search snippets."""

    name: str
    role: str = ""
    company_name: str = ""
    department_or_team: str = ""
    technical_specialization: list[str] = Field(default_factory=list)
    public_profile_url: str = ""
    public_email: str = ""
    source_url: str = ""
    evidence_excerpt: str = ""
    has_current_employment_signal: bool = False
    is_outdated_bio: bool = False
    conflicting_company_detected: bool = False
    uncertainty_flags: list[str] = Field(default_factory=list)
    extraction_method: Literal["nvidia_llm", "heuristic_fallback", "mock_fixture"] = (
        "nvidia_llm"
    )


class RecruiterVerificationResult(BaseModel):
    """Multi-tier verification distinguishing profile presence from verified affiliation."""

    verification_status: VerificationStatus = "needs_verification"
    is_official_company_source: bool = False
    is_third_party_source: bool = False
    has_accessible_profile_url: bool = False
    is_restricted_profile_url: bool = False
    current_employment_confirmed: bool = False
    is_outdated: bool = False
    has_conflicting_affiliation: bool = False
    has_explicit_public_email: bool = False
    notes: list[str] = Field(default_factory=list)


class RecruiterRelevanceResult(BaseModel):
    """Deterministic, explainable 0–100 relevance assessment for internship outreach."""

    role_category: RecruiterRoleCategory = "unknown"
    relevance_score: float = Field(ge=0, le=100)
    relevance_note: str = ""
    matched_signals: list[str] = Field(default_factory=list)


class RecruiterResearchRunResult(BaseModel):
    """Factual summary of a RecruiterResearchEngine execution."""

    mode: Literal["live", "mock"]
    research_run_id: str
    companies_targeted: list[str] = Field(default_factory=list)
    companies_skipped_fresh: int = 0
    contacts_extracted: int = 0
    recruiters_created: int = 0
    recruiters_updated: int = 0
    duplicates_skipped: int = 0
    collisions_preserved: int = 0
    paused: bool = False
    errors: list[str] = Field(default_factory=list)
    recruiter_ids: list[str] = Field(default_factory=list)
    execution_id: str | None = None
