"""Structured Pydantic v2 models for Milestone 2 Internship Discovery."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

VerificationStatus = Literal[
    "verified",
    "partially_verified",
    "needs_verification",
    "unverified",
]

EligibilityStatus = Literal[
    "eligible",
    "ineligible",
    "needs_verification",
]

FreshnessStatus = Literal[
    "active",
    "expiring_soon",
    "expired",
    "stale",
    "unknown_deadline",
]

WorkMode = Literal["Remote", "Hybrid", "Onsite", "Unknown"]


class SearchResult(BaseModel):
    """Raw search hit returned by Tavily or an explicit mock provider."""

    title: str
    url: str
    content: str = ""
    raw_content: str = ""
    published_date: str | None = None
    score: float = 0.0
    source_provider: str = "tavily"
    is_mock: bool = False


class CareerPageCandidate(BaseModel):
    """Classified official company or institutional career page."""

    url: str
    domain: str
    organization_name: str
    category: Literal[
        "official_company",
        "government_research",
        "academic_institution",
        "verified_portal",
        "third_party_other",
    ]
    is_official: bool
    reason: str = ""


class ExtractedOpportunity(BaseModel):
    """Structured internship fields extracted from a real search result or mock fixture."""

    is_internship: bool = True
    company_name: str = "Unknown"
    position: str = "Unknown"
    description: str = ""
    official_apply_url: str | None = None
    source_url: str
    deadline: date | None = None
    duration: str | None = None
    stipend: str | None = None
    is_paid: bool | None = None
    location: str | None = None
    work_mode: WorkMode = "Unknown"
    eligibility_text: str = ""
    required_skills: list[str] = Field(default_factory=list)
    start_window_hint: str | None = None
    uncertainty_flags: list[str] = Field(default_factory=list)
    extraction_method: Literal["nvidia_llm", "heuristic_fallback", "mock_fixture"] = (
        "nvidia_llm"
    )


class EligibilityEvaluation(BaseModel):
    """Profile-grounded three-state eligibility decision."""

    status: EligibilityStatus
    reasons: list[str] = Field(default_factory=list)
    evidence_snippets: list[str] = Field(default_factory=list)


class ScoreBreakdown(BaseModel):
    """Weighted 0–100 relevance score breakdown across all 7 required criteria."""

    technical_relevance: float = Field(ge=0, le=30)
    academic_eligibility: float = Field(ge=0, le=15)
    duration_compatibility: float = Field(ge=0, le=15)
    location_preference: float = Field(ge=0, le=15)
    stipend_payment: float = Field(ge=0, le=10)
    career_growth_potential: float = Field(ge=0, le=10)
    application_deadline: float = Field(ge=0, le=5)

    @property
    def total(self) -> float:
        return round(
            self.technical_relevance
            + self.academic_eligibility
            + self.duration_compatibility
            + self.location_preference
            + self.stipend_payment
            + self.career_growth_potential
            + self.application_deadline,
            2,
        )

    def as_dict(self) -> dict[str, float]:
        return {
            "technical_relevance": round(self.technical_relevance, 2),
            "academic_eligibility": round(self.academic_eligibility, 2),
            "duration_compatibility": round(self.duration_compatibility, 2),
            "location_preference": round(self.location_preference, 2),
            "stipend_payment": round(self.stipend_payment, 2),
            "career_growth_potential": round(self.career_growth_potential, 2),
            "application_deadline": round(self.application_deadline, 2),
        }


class FreshnessAssessment(BaseModel):
    """Computed freshness and expiry status for an opportunity."""

    status: FreshnessStatus
    days_until_deadline: int | None = None
    days_since_checked: int = 0
    is_expired: bool = False
    is_stale: bool = False
    note: str = ""


class ProcessedOpportunity(BaseModel):
    """Fully evaluated opportunity ready for persistent storage."""

    dedup_key: str
    company_name: str
    position: str
    description: str
    official_apply_url: str
    source_url: str
    discovered_at: datetime
    deadline: date | None
    duration: str
    stipend: str
    is_paid: bool | None
    location: str
    work_mode: str
    eligibility_text: str
    eligibility_status: EligibilityStatus
    required_skills: list[str]
    relevance_score: float
    score_breakdown: dict[str, float]
    verification_status: VerificationStatus
    uncertainty_notes: str
    freshness: FreshnessAssessment


class DiscoveryRunResult(BaseModel):
    """Factual summary of a single InternshipDiscoveryEngine run."""

    mode: Literal["live", "mock"]
    queries_executed: list[str] = Field(default_factory=list)
    search_results_received: int = 0
    career_pages_identified: int = 0
    opportunities_extracted: int = 0
    opportunities_saved: int = 0
    duplicates_skipped: int = 0
    non_internships_skipped: int = 0
    expired_flagged: int = 0
    paused: bool = False
    errors: list[str] = Field(default_factory=list)
    saved_ids: list[str] = Field(default_factory=list)
    execution_id: str | None = None
