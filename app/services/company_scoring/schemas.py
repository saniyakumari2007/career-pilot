"""Structured Pydantic v2 models for Company Priority Scoring & Verification."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FactorDataStatus = Literal[
    "verified_evidence",
    "partial_evidence",
    "missing",
    "confirmed_mismatch",
]

ConfidenceLevel = Literal[
    "high",
    "medium",
    "low",
    "insufficient_evidence",
]

FACTOR_WEIGHTS: dict[str, float] = {
    "technical_relevance": 30.0,
    "internship_track_record": 15.0,
    "academic_alignment": 15.0,
    "location_suitability": 15.0,
    "compensation_and_paid_potential": 10.0,
    "career_growth_potential": 10.0,
    "source_and_research_recency": 5.0,
}


class FactorEvaluation(BaseModel):
    """Single scoring factor evaluation with explicit evidence and missing-data state."""

    factor_key: str
    label: str
    weight: float = Field(gt=0, le=100)
    data_status: FactorDataStatus
    raw_score: float | None = Field(default=None, ge=0, le=100)
    effective_score: float | None = Field(default=None, ge=0, le=100)
    evidence: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)
    missing_reason: str = ""


class ConfidenceAssessment(BaseModel):
    """Independent assessment of evidence reliability and completeness."""

    level: ConfidenceLevel
    confidence_score: float = Field(ge=0, le=100)
    evidence_coverage_pct: float = Field(ge=0, le=100)
    observed_factor_count: int = Field(ge=0)
    missing_factors: list[str] = Field(default_factory=list)
    source_quality: str = ""
    freshness_status: str = ""
    has_conflicts: bool = False
    reasons: list[str] = Field(default_factory=list)


class LinkedOpportunityFitSummary(BaseModel):
    """Separate summary of M2 opportunity-level fit scores (not mixed into company score)."""

    linked_count: int = 0
    active_count: int = 0
    best_opportunity_score: float | None = None
    average_opportunity_score: float | None = None
    note: str = ""


class CompanyScoreResult(BaseModel):
    """Complete deterministic, explainable evaluation for a single Company."""

    company_id: str
    company_name: str
    company_priority_score: float = Field(ge=0, le=100)
    normalized_observed_score: float = Field(ge=0, le=100)
    coverage_factor: float = Field(ge=0, le=1)
    factor_evaluations: list[FactorEvaluation]
    confidence: ConfidenceAssessment
    linked_opportunity_fit: LinkedOpportunityFitSummary
    explanation: str
    recommendations: list[str] = Field(default_factory=list)
    dependency_fingerprint: str = ""

    def to_breakdown_dict(self) -> dict[str, object]:
        """Serialize breakdown into JSON-safe dict compatible with `Company.company_score_breakdown`."""
        breakdown: dict[str, object] = {
            f.factor_key: (f.effective_score if f.effective_score is not None else None)
            for f in self.factor_evaluations
        }
        breakdown["normalized_observed_score"] = self.normalized_observed_score
        breakdown["coverage_factor"] = self.coverage_factor
        breakdown["confidence_level"] = self.confidence.level
        breakdown["confidence_score"] = self.confidence.confidence_score
        breakdown["evidence_coverage_pct"] = self.confidence.evidence_coverage_pct
        breakdown["missing_factors"] = list(self.confidence.missing_factors)
        breakdown["dependency_fingerprint"] = self.dependency_fingerprint
        breakdown["linked_opportunity_fit"] = self.linked_opportunity_fit.model_dump()
        return breakdown


class ScoringRunResult(BaseModel):
    """Factual summary of a CompanyScoringPipeline execution."""

    companies_evaluated: int = 0
    companies_updated: int = 0
    companies_skipped_unchanged: int = 0
    companies_failed: int = 0
    paused: bool = False
    errors: list[str] = Field(default_factory=list)
    company_ids: list[str] = Field(default_factory=list)
    execution_id: str | None = None
