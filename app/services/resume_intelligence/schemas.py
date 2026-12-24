"""Pydantic schemas for Milestone 7 Resume Intelligence."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ParseStatus = Literal["parsed", "scanned_or_empty", "failed", "manual", "pending"]


class ParsedResumeResult(BaseModel):
    """Structured result from PDF resume extraction."""

    parse_status: ParseStatus
    page_count: int = 0
    extracted_text: str = ""
    sections: dict[str, str] = Field(default_factory=dict)
    extracted_skills: list[str] = Field(default_factory=list)
    extracted_projects: list[str] = Field(default_factory=list)
    extracted_certifications: list[str] = Field(default_factory=list)
    extracted_achievements: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ResumeQualityReport(BaseModel):
    """10-dimension resume quality assessment separate from job suitability."""

    quality_score: float = Field(ge=0.0, le=100.0)
    section_assessments: dict[str, str] = Field(default_factory=dict)
    missing_information: list[str] = Field(default_factory=list)
    weak_descriptions: list[str] = Field(default_factory=list)
    recommendations: list[dict[str, str]] = Field(default_factory=list)


class ATSCompatibilityReport(BaseModel):
    """Transparent heuristic ATS readability & formatting assessment (not a proprietary ATS guarantee)."""

    heuristic_score: float = Field(ge=0.0, le=100.0)
    disclaimer: str = (
        "Heuristic assessment of formatting, text extractability, standard headings, and keyword coverage; "
        "not a reproduction or guarantee of any employer's proprietary ATS algorithm."
    )
    checks: dict[str, str] = Field(default_factory=dict)
    parsing_issues: list[str] = Field(default_factory=list)
    keyword_coverage_pct: float | None = None
    recommendations: list[str] = Field(default_factory=list)


class ResumeComparisonResult(BaseModel):
    """Structured diff summary between two ResumeVersion records."""

    version_a_id: str
    version_a_label: str
    version_b_id: str
    version_b_label: str
    added_skills: list[str] = Field(default_factory=list)
    removed_skills: list[str] = Field(default_factory=list)
    shared_skills: list[str] = Field(default_factory=list)
    quality_delta: float | None = None
