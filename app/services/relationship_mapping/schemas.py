"""Structured Pydantic v2 models for Recruiter-Opportunity Relationship Mapping."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RelationshipType = Literal[
    "explicit_role_contact",
    "department_or_domain_match",
    "university_hiring_match",
    "general_company_contact",
    "needs_verification",
]

RelationshipConfidence = Literal["high", "medium", "low"]


class RelationshipMatchCandidate(BaseModel):
    """Deterministic match evaluation for a single (recruiter, opportunity) pair."""

    company_id: str
    recruiter_id: str
    opportunity_id: str
    relationship_type: RelationshipType
    confidence_level: RelationshipConfidence
    match_score: float = Field(ge=0, le=100)
    verification_status: str
    evidence_summary: str
    source_urls: list[str] = Field(default_factory=list)
    is_confirmed: bool = False


class RelationshipMappingRunResult(BaseModel):
    """Factual summary of a RelationshipMappingEngine run."""

    opportunities_linked_to_companies: int = 0
    ambiguous_opportunities_skipped: int = 0
    pairs_evaluated: int = 0
    links_created: int = 0
    links_updated: int = 0
    links_unchanged: int = 0
    excluded_contacts: int = 0
    paused: bool = False
    errors: list[str] = Field(default_factory=list)
    link_ids: list[str] = Field(default_factory=list)
    execution_id: str | None = None
