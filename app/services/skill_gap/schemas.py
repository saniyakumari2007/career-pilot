"""Pydantic schemas for Milestone 7 Skill Gap Analysis & Learning Roadmap."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EvidenceStatus = Literal[
    "demonstrated",
    "listed_not_demonstrated",
    "partially_aligned",
    "missing",
    "needs_verification",
]


class LearningRoadmapItem(BaseModel):
    """Practical, truthful learning recommendation for an identified skill gap."""

    skill_name: str
    why_it_matters: str
    current_evidence: str
    expected_outcome: str
    learning_sequence: list[str] = Field(default_factory=list)
    practical_exercise: str
    relevant_project_opportunity: str
    reputable_resources: list[str] = Field(default_factory=list)
    progress_status: str = "not_started"


class SkillGapItem(BaseModel):
    """Evaluated skill comparing market demand against user/resume/project evidence."""

    skill_name: str
    category: str
    evidence_status: EvidenceStatus
    demand_count: int = 0
    priority_score: float = Field(ge=0.0, le=100.0)
    priority_label: Literal["high", "medium", "low"]
    in_resume: bool = False
    in_projects: bool = False
    in_profile: bool = False
    roadmap: LearningRoadmapItem | None = None


class SkillGapReport(BaseModel):
    """Aggregated skill gap analysis across discovered opportunities and active resume."""

    opportunities_analyzed: int = 0
    active_resume_label: str = ""
    items: list[SkillGapItem] = Field(default_factory=list)
    demonstrated_count: int = 0
    listed_only_count: int = 0
    missing_count: int = 0
