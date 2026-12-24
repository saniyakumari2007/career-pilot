"""Registry describing the Career Manager and the 10 specialized agents."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentDefinition:
    key: str
    name: str
    milestone: str
    responsibility: str
    requires_approval: bool = False
    status: str = "Planned"


AGENT_REGISTRY: tuple[AgentDefinition, ...] = (
    AgentDefinition(
        key="career_manager",
        name="Career Manager Agent",
        milestone="M9",
        responsibility=(
            "Central LangGraph supervisor: assigns tasks, tracks execution, "
            "handles failures, prevents duplicates, manages priorities, and builds reports."
        ),
        status="Active (M9)",
    ),
    AgentDefinition(
        key="internship_discovery",
        name="Internship Discovery Agent",
        milestone="M2",
        responsibility="Discovers verified internships, checks eligibility, extracts JDs, and scores fit.",
        status="Active (M2)",
    ),
    AgentDefinition(
        key="company_intelligence",
        name="Company Intelligence Agent",
        milestone="M3",
        responsibility="Researches products, AI/ML work, hiring pages, and caches company intelligence.",
        status="Active (M3)",
    ),
    AgentDefinition(
        key="recruiter_research",
        name="Recruiter Research Agent",
        milestone="M3",
        responsibility="Identifies publicly available recruiters, managers, researchers, and alumni.",
        status="Active (M3)",
    ),
    AgentDefinition(
        key="email_outreach",
        name="Email Outreach Agent",
        milestone="M4",
        responsibility="Prepares personalized Gmail drafts, organizes threads, and tracks replies.",
        requires_approval=True,
        status="Active (M4)",
    ),
    AgentDefinition(
        key="linkedin_networking",
        name="LinkedIn Networking Assistant",
        milestone="M5",
        responsibility="Drafts personalized connection notes and follow-ups without scraping or automation.",
        requires_approval=True,
        status="Active (M5)",
    ),
    AgentDefinition(
        key="application_assistant",
        name="Application Assistant",
        milestone="M6",
        responsibility="Prepares answers, organizes documents, checks eligibility, and tracks deadlines.",
        requires_approval=True,
        status="Active (M6)",
    ),
    AgentDefinition(
        key="resume_intelligence",
        name="Resume Intelligence Agent",
        milestone="M7",
        responsibility="Parses PDF resumes, runs ATS checks, suggests grounded edits, and versions drafts.",
        requires_approval=True,
        status="Active (M7)",
    ),
    AgentDefinition(
        key="skill_gap_analysis",
        name="Skill Gap Analysis Agent",
        milestone="M7",
        responsibility="Aggregates market skill demand across opportunities and recommends learning priorities.",
        status="Active (M7)",
    ),
    AgentDefinition(
        key="interview_preparation",
        name="Interview Preparation Agent",
        milestone="M8",
        responsibility="Generates role-specific Python, DSA, GenAI, and project questions with mock tracking.",
        status="Active (M8)",
    ),
    AgentDefinition(
        key="career_market_intelligence",
        name="Career Market Intelligence Agent",
        milestone="M8",
        responsibility="Tracks emerging AI roles, hiring programmes, and writes monthly market reports.",
        status="Active (M8)",
    ),
)
