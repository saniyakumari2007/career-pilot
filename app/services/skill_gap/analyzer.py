"""Milestone 7 Skill Gap Analysis & Learning Roadmap Engine."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Opportunity, ResumeVersion, Skill, UserProfile
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.resume_repo import get_active_resume
from app.database.repositories.skill_repo import upsert_skill
from app.logging_system.activity_logger import ActivityLogger
from app.services.skill_gap.schemas import (
    EvidenceStatus,
    LearningRoadmapItem,
    SkillGapItem,
    SkillGapReport,
)

_SKILL_CATALOG: tuple[tuple[str, str, float, list[str], str], ...] = (
    (
        "Python",
        "Programming",
        95.0,
        ["Official Python Tutorial (docs.python.org)", "Real Python Core Guides"],
        "Build a typed CLI utility with pytest unit tests.",
    ),
    (
        "Generative AI",
        "AI/ML",
        95.0,
        ["DeepLearning.AI Free Short Courses", "Hugging Face LLM Course"],
        "Document an end-to-end prompt/evaluation benchmark in GENESIS.",
    ),
    (
        "Agentic AI",
        "AI/ML",
        92.0,
        ["LangGraph Official Documentation", "Anthropic Building Effective Agents Guide"],
        "Add bounded tool-retry & state-recovery tests to a multi-agent workflow.",
    ),
    (
        "LangGraph",
        "Frameworks",
        90.0,
        ["LangGraph Quickstart & StateGraph Docs"],
        "Implement a stateful graph with checkpointing and conditional edges.",
    ),
    (
        "RAG",
        "AI/ML",
        90.0,
        ["Hugging Face Cookbook: RAG", "LlamaIndex / LangChain Conceptual Guides"],
        "Build an evaluated chunking + retrieval pipeline with citation verification.",
    ),
    (
        "LLM",
        "AI/ML",
        88.0,
        ["Andrej Karpathy Zero-to-Hero / Intro to LLMs", "Hugging Face Transformers Docs"],
        "Compare structured JSON extraction across prompt strategies.",
    ),
    (
        "NLP",
        "AI/ML",
        82.0,
        ["Stanford CS224N Lecture Notes", "Hugging Face NLP Course"],
        "Implement named-entity & semantic similarity evaluation on sample texts.",
    ),
    (
        "PyTorch",
        "Frameworks",
        84.0,
        ["PyTorch Official Tutorials (pytorch.org/tutorials)"],
        "Train and evaluate a small classification/embedding model in PyTorch.",
    ),
    (
        "FastAPI",
        "Backend",
        78.0,
        ["FastAPI Official Tutorial (fastapi.tiangolo.com)"],
        "Expose a Pydantic-validated REST endpoint with pytest TestClient.",
    ),
    (
        "Docker",
        "DevOps",
        75.0,
        ["Docker Official Getting Started Guide (docs.docker.com)"],
        "Containerize a Python service with a multi-stage Dockerfile.",
    ),
    (
        "SQL",
        "Data",
        76.0,
        ["SQLite Official Docs", "PostgreSQL Tutorial"],
        "Write indexed queries and migration checks for relational schemas.",
    ),
    (
        "TensorFlow",
        "Frameworks",
        65.0,
        ["TensorFlow Official Keras Guides"],
        "Build a baseline Keras model and log validation metrics.",
    ),
)


def _classify_skill_evidence(
    *,
    skill_lower: str,
    resume_skills_lower: set[str],
    project_blob_lower: str,
    profile_interests_lower: set[str],
    existing_skill: Skill | None,
) -> tuple[EvidenceStatus, bool, bool, bool, str]:
    in_resume = any(skill_lower in rs or rs in skill_lower for rs in resume_skills_lower)
    in_projects = bool(re.search(rf"\b{re.escape(skill_lower)}\b", project_blob_lower))
    in_profile = any(skill_lower in pi or pi in skill_lower for pi in profile_interests_lower)

    if existing_skill and existing_skill.learning_status == "demonstrated" and existing_skill.evidence_notes:
        return "demonstrated", in_resume, in_projects, in_profile, f"User evidence: {existing_skill.evidence_notes}"
    if in_projects and in_resume:
        return "demonstrated", True, True, in_profile, "Supported by both resume skills and stored project descriptions."
    if in_projects:
        return "partially_aligned", in_resume, True, in_profile, "Referenced in project work; verify explicit listing on resume."
    if in_resume:
        # Never assume mastery merely because it appears in a resume
        return "listed_not_demonstrated", True, False, in_profile, "Listed in resume without linked project/practical evidence."
    if in_profile:
        return "needs_verification", False, False, True, "Listed in profile interests; add project evidence or resume entry."
    return "missing", False, False, False, "Not found in active resume, projects, or verified skills."


class SkillGapEngine:
    """Aggregates opportunity skill demand and builds evidence-grounded learning roadmaps."""

    def __init__(self, *, activity_logger: ActivityLogger | None = None) -> None:
        self._logger = activity_logger or ActivityLogger()

    def run_analysis(self, session: Session, *, persist: bool = True) -> SkillGapReport:
        opportunities = list(session.scalars(select(Opportunity)).all())
        active_resume: ResumeVersion | None = get_active_resume(session)
        profile: UserProfile | None = get_profile(session)
        existing_skills = {
            s.name.lower(): s for s in session.scalars(select(Skill)).all()
        }

        resume_skills_lower = {
            s.strip().lower() for s in (active_resume.extracted_skills if active_resume else []) if s.strip()
        }
        project_parts = list(active_resume.extracted_projects if active_resume else [])
        if profile and profile.flagship_project:
            project_parts.append(profile.flagship_project)
        project_blob_lower = "\n".join(project_parts).lower()

        profile_interests_lower = {
            i.strip().lower() for i in (profile.primary_interests if profile else []) if i.strip()
        }

        opp_blobs = [f"{o.position}\n{o.description}\n{o.eligibility_text}".lower() for o in opportunities]

        items: list[SkillGapItem] = []
        demo_cnt = 0
        listed_cnt = 0
        missing_cnt = 0

        for skill_name, category, base_ai_weight, resources, exercise in _SKILL_CATALOG:
            sk_lower = skill_name.lower()
            demand = sum(1 for blob in opp_blobs if re.search(rf"\b{re.escape(sk_lower)}\b", blob))
            existing = existing_skills.get(sk_lower)

            ev_status, in_res, in_proj, in_prof, ev_text = _classify_skill_evidence(
                skill_lower=sk_lower,
                resume_skills_lower=resume_skills_lower,
                project_blob_lower=project_blob_lower,
                profile_interests_lower=profile_interests_lower,
                existing_skill=existing,
            )

            # Priority considers demand frequency + GenAI/AI relevance + gap severity
            demand_boost = min(35.0, demand * 12.0)
            gap_boost = 15.0 if ev_status in ("missing", "listed_not_demonstrated") else 0.0
            prio_score = round(min(100.0, 0.50 * base_ai_weight + demand_boost + gap_boost), 2)
            prio_label = "high" if prio_score >= 70.0 else ("medium" if prio_score >= 45.0 else "low")

            roadmap = LearningRoadmapItem(
                skill_name=skill_name,
                why_it_matters=(
                    f"Requested in {demand} discovered opportunity/opportunities and relevant to {category} internship roles."
                ),
                current_evidence=ev_text,
                expected_outcome=f"Produce verifiable code/project evidence demonstrating {skill_name}.",
                learning_sequence=[
                    f"Review core documentation for {skill_name}",
                    f"Complete hands-on exercise: {exercise}",
                    "Document outcome and tests in GitHub / GENESIS / CAREER PILOT",
                ],
                practical_exercise=exercise,
                relevant_project_opportunity="GENESIS or CAREER PILOT extension",
                reputable_resources=resources,
                progress_status=existing.learning_status if existing else ("demonstrated" if ev_status == "demonstrated" else "not_started"),
            )

            if ev_status == "demonstrated":
                demo_cnt += 1
            elif ev_status == "listed_not_demonstrated":
                listed_cnt += 1
            elif ev_status == "missing":
                missing_cnt += 1

            if persist:
                upsert_skill(
                    session,
                    name=skill_name,
                    category=category,
                    user_has_skill=(ev_status == "demonstrated"),
                    demand_count=demand,
                    priority=prio_label,
                    priority_score=prio_score,
                    evidence_status=ev_status,
                    learning_recommendation=exercise,
                    roadmap_details=roadmap.model_dump(mode="json"),
                )

            items.append(
                SkillGapItem(
                    skill_name=skill_name,
                    category=category,
                    evidence_status=ev_status,
                    demand_count=demand,
                    priority_score=prio_score,
                    priority_label=prio_label,
                    in_resume=in_res,
                    in_projects=in_proj,
                    in_profile=in_prof,
                    roadmap=roadmap,
                )
            )

        items.sort(key=lambda x: (x.priority_score, x.demand_count), reverse=True)
        self._logger.log_action(
            session,
            agent_name="skill_gap",
            task_description="Executed Skill Gap & Learning Roadmap analysis",
            execution_status="success",
            output_summary=f"opps={len(opportunities)}, demonstrated={demo_cnt}, listed_only={listed_cnt}, missing={missing_cnt}",
        )
        return SkillGapReport(
            opportunities_analyzed=len(opportunities),
            active_resume_label=active_resume.version_label if active_resume else "None",
            items=items,
            demonstrated_count=demo_cnt,
            listed_only_count=listed_cnt,
            missing_count=missing_cnt,
        )
