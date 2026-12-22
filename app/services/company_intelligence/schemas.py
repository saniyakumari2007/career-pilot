"""Structured Pydantic v2 models for the Company Intelligence Agent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

OrganizationCategory = Literal[
    "government",
    "research_lab",
    "university",
    "startup",
    "private_company",
    "public_company",
    "nonprofit",
    "other",
    "unknown",
]

InternshipAvailability = Literal[
    "confirmed_available",
    "no_current_opening_found",
    "historical_openings",
    "unknown",
    "needs_verification",
]

VerificationStatus = Literal[
    "verified",
    "partially_verified",
    "needs_verification",
    "unverified",
]


class SourceVerificationResult(BaseModel):
    """Evidence-backed verification summary for a company's public sources."""

    official_website_url: str = ""
    official_careers_url: str = ""
    verified_domain: str = ""
    institutional_hint: str = ""
    credible_source_urls: list[str] = Field(default_factory=list)
    all_source_urls: list[str] = Field(default_factory=list)
    has_official_website: bool = False
    has_official_careers_page: bool = False
    conflicting_domains_detected: bool = False
    verification_status: VerificationStatus = "needs_verification"
    notes: list[str] = Field(default_factory=list)


class ExtractedCompanyInfo(BaseModel):
    """Grounded company intelligence extracted from search results or mock fixtures."""

    name: str
    website_url: str = ""
    careers_url: str = ""
    organization_category: OrganizationCategory = "unknown"
    primary_products: str = ""
    ai_ml_activities: str = ""
    research_activities: str = ""
    technical_domains: list[str] = Field(default_factory=list)
    relevant_departments: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    headquarters_location: str = ""
    recruitment_info: str = ""
    hiring_signals: list[str] = Field(default_factory=list)
    internship_availability: InternshipAvailability = "unknown"
    internship_information: str = ""
    source_urls: list[str] = Field(default_factory=list)
    uncertainty_flags: list[str] = Field(default_factory=list)
    extraction_method: Literal["nvidia_llm", "heuristic_fallback", "mock_fixture"] = (
        "nvidia_llm"
    )


class CompanyResearchRunResult(BaseModel):
    """Factual summary of a CompanyIntelligenceEngine execution."""

    mode: Literal["live", "mock"]
    research_run_id: str
    targets_requested: list[str] = Field(default_factory=list)
    companies_created: int = 0
    companies_updated: int = 0
    companies_skipped_fresh: int = 0
    companies_failed: int = 0
    opportunities_linked: int = 0
    paused: bool = False
    errors: list[str] = Field(default_factory=list)
    company_ids: list[str] = Field(default_factory=list)
    execution_id: str | None = None
