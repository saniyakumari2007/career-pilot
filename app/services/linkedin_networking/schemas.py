"""Pydantic schemas for Milestone 5 LinkedIn Networking Assistant."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

NetworkingMessageType = Literal[
    "connection_request",
    "recruiter_networking",
    "technical_networking",
    "research_networking",
    "follow_up",
]

ConfidenceLevel = Literal["High", "Medium", "Low"]


class NetworkingRelevanceResult(BaseModel):
    """Deterministic 0-100 professional relevance assessment separate from company/opportunity scores."""

    score: float = Field(ge=0.0, le=100.0)
    confidence: ConfidenceLevel
    explanation: str
    missing_evidence: list[str] = Field(default_factory=list)
    verification_status: str
    factor_scores: dict[str, float] = Field(default_factory=dict)
    is_hiring_authority_confirmed: bool = False


class LinkedInMessageRequest(BaseModel):
    """Input parameters for generating a grounded LinkedIn networking message."""

    recruiter_id: str
    company_id: str | None = None
    opportunity_id: str | None = None
    message_type: NetworkingMessageType = "connection_request"
    custom_focus: str = ""
    parent_networking_id: str | None = None
    use_llm: bool = True


class GeneratedLinkedInMessage(BaseModel):
    """Structured output from LinkedInMessageGenerator."""

    message_type: NetworkingMessageType
    content: str
    char_count: int
    max_chars: int
    generation_mode: Literal["nvidia_llm", "deterministic_fallback", "mock"]
    warnings: list[str] = Field(default_factory=list)
    evidence_used: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)


class LinkedInDiscoveryResult(BaseModel):
    """Summary of a compliance-first LinkedIn public contact discovery run."""

    mode: Literal["live", "mock"]
    company_id: str | None = None
    company_name: str
    contacts_discovered: int = 0
    contacts_saved: int = 0
    contacts_updated: int = 0
    links_created: int = 0
    status: Literal["completed", "paused", "failed"] = "completed"
    errors: list[str] = Field(default_factory=list)
    activity_run_id: str = ""


class FollowUpCheckResult(BaseModel):
    """Summary of a follow-up eligibility scan and draft preparation."""

    checked_count: int = 0
    due_count: int = 0
    created_drafts: int = 0
    skipped_existing: int = 0
    due_record_ids: list[str] = Field(default_factory=list)
