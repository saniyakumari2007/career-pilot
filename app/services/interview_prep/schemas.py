"""Pydantic schemas for Milestone 8 Interview Preparation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

QuestionCategory = Literal[
    "technical_fundamentals",
    "programming_concepts",
    "dsa_problem_solving",
    "project_based",
    "resume_based",
    "job_description_specific",
    "company_and_role_research",
    "behavioral",
    "scenario_based",
]


class GeneratedQuestion(BaseModel):
    """Structured interview question grounded in profile, resume, and opportunity."""

    category: QuestionCategory
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    relevant_skill: str
    question_text: str
    why_it_matters: str
    expected_concepts: list[str] = Field(default_factory=list)
    suggested_structure: str
    user_project_ref: str = ""
    source_evidence: str = ""


class AnswerEvaluation(BaseModel):
    """Transparent 6-criterion evaluation of a mock interview answer."""

    score: float = Field(ge=0.0, le=100.0)
    criteria_scores: dict[str, float] = Field(default_factory=dict)
    matched_concepts: list[str] = Field(default_factory=list)
    missing_concepts: list[str] = Field(default_factory=list)
    evaluation_status: Literal[
        "practice_completed",
        "answer_evaluated",
        "concept_demonstrated",
        "needs_practice",
    ]
    feedback: str
    disclaimer: str = (
        "Evaluates conceptual coverage and structure against expected technical criteria; "
        "does not measure personality, intelligence, or overall employability."
    )


class DSAProblemSpec(BaseModel):
    """Structured DSA problem specification (Java primary)."""

    topic: str
    problem_title: str
    language: str = "Java"
    difficulty: Literal["Easy", "Medium", "Hard"] = "Medium"
    problem_statement: str
    constraints_text: str
    hints: list[str] = Field(default_factory=list)
    expected_approach: str
    time_complexity: str
    space_complexity: str
    test_cases: list[str] = Field(default_factory=list)
