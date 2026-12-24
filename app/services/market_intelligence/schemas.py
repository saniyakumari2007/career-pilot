"""Pydantic schemas for Milestone 8 Career Market Intelligence."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CareerRecommendation(BaseModel):
    """Evidence-backed actionable recommendation combining M2-M8 signals."""

    title: str
    category: Literal["skill", "interview", "application", "project"]
    priority: Literal["high", "medium", "low"]
    reasoning: str
    evidence: list[str] = Field(default_factory=list)


class MarketIntelligenceSummary(BaseModel):
    """Observed internship market snapshot with explicit sample-size transparency."""

    sample_size: int
    is_sufficient_sample: bool
    sample_notice: str
    top_skills: list[tuple[str, int]] = Field(default_factory=list)
    role_categories: dict[str, int] = Field(default_factory=dict)
    locations: dict[str, int] = Field(default_factory=dict)
    durations: dict[str, int] = Field(default_factory=dict)
    research_and_gov_count: int = 0
    verified_stipend_count: int = 0
    source_urls: list[str] = Field(default_factory=list)
    confidence: Literal["High", "Medium", "Low", "Insufficient"]
