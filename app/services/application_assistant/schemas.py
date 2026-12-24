"""Pydantic schemas for Milestone 6 Intelligent Application Assistant."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

EligibilityLabel = Literal["Eligible", "Ineligible", "Needs Verification"]
ConfidenceLabel = Literal["High", "Medium", "Low", "Limited"]


class ApplicationEligibilityResult(BaseModel):
    """Conservative, evidence-grounded eligibility assessment for an application."""

    result: EligibilityLabel
    confidence: ConfidenceLabel
    evidence: list[str] = Field(default_factory=list)
    source_url: str = ""
    missing_information: list[str] = Field(default_factory=list)
    reasoning: str
    assessed_at: datetime
    checked_criteria: dict[str, str] = Field(default_factory=dict)


class ResumeMatchResult(BaseModel):
    """Resume-to-opportunity suitability assessment separate from evidence confidence."""

    match_score: float = Field(ge=0.0, le=100.0)
    confidence: ConfidenceLabel
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    relevant_projects: list[str] = Field(default_factory=list)
    relevant_experience: list[str] = Field(default_factory=list)
    improvement_suggestions: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    is_limited_by_missing_jd: bool = False


class FormFieldMapping(BaseModel):
    """Single application form field mapped from verified profile data."""

    field_name: str
    suggested_value: str
    source: str
    needs_manual_review: bool = False
    is_sensitive: bool = False
    missing: bool = False


class DocumentRequirement(BaseModel):
    """Tracked document requirement for an internship application."""

    document_name: str
    required: bool = True
    available: bool = False
    verified: bool = False
    file_reference: str = ""
    notes: str = ""


class PreparationPackage(BaseModel):
    """Complete grounded preparation bundle for an application."""

    recommended_resume_id: str | None = None
    recommended_resume_label: str = ""
    resume_suggestions: list[str] = Field(default_factory=list)
    cover_letter_draft: str = ""
    cover_letter_mode: Literal["nvidia_llm", "deterministic_fallback"] = "deterministic_fallback"
    form_fields: list[FormFieldMapping] = Field(default_factory=list)
    relevant_projects: list[str] = Field(default_factory=list)
    relevant_skills_summary: str = ""
    documents_checklist: list[DocumentRequirement] = Field(default_factory=list)
    preparation_notes: list[str] = Field(default_factory=list)
    verification_required_items: list[str] = Field(default_factory=list)


class DeadlineAlert(BaseModel):
    """Single deadline reminder or missing-deadline alert."""

    application_id: str
    company_name: str
    position: str
    deadline: date | None = None
    days_remaining: int | None = None
    alert_type: Literal["reminder", "expired", "missing_deadline"]
    offset_days: int | None = None
    message: str


class DeadlineMonitorResult(BaseModel):
    """Summary of a deadline monitoring sweep in Asia/Kolkata timezone."""

    checked_count: int = 0
    approaching_alerts: list[DeadlineAlert] = Field(default_factory=list)
    expired_updated: list[str] = Field(default_factory=list)
    missing_deadlines: list[str] = Field(default_factory=list)


class ApplicationWorkflowResult(BaseModel):
    """Result of preparing an application end-to-end via ApplicationAssistantEngine."""

    application_id: str
    created: bool
    status: str
    eligibility: ApplicationEligibilityResult
    resume_match: ResumeMatchResult
    preparation: PreparationPackage
    activity_execution_id: str = ""
