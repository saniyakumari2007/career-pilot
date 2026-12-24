"""Resume-to-opportunity matching service (suitability separated from confidence)."""

from __future__ import annotations

import re

from app.database.models import Opportunity, ResumeVersion, Skill, UserProfile
from app.services.application_assistant.schemas import ConfidenceLabel, ResumeMatchResult

_TECH_CATALOG: tuple[str, ...] = (
    "python",
    "generative ai",
    "genai",
    "agentic ai",
    "langgraph",
    "langchain",
    "llm",
    "large language models",
    "rag",
    "nlp",
    "natural language processing",
    "machine learning",
    "deep learning",
    "pytorch",
    "tensorflow",
    "scikit-learn",
    "sql",
    "fastapi",
    "streamlit",
    "docker",
    "git",
    "huggingface",
    "transformers",
)


def _extract_catalog_terms(text: str) -> list[str]:
    lowered = text.lower()
    found: list[str] = []
    for term in _TECH_CATALOG:
        if re.search(rf"\b{re.escape(term)}\b", lowered):
            found.append(term)
    return found


def match_resume_to_opportunity(
    *,
    opportunity: Opportunity | None = None,
    position: str = "",
    description: str = "",
    profile: UserProfile | None = None,
    resume_version: ResumeVersion | None = None,
    tracked_skills: list[Skill] | None = None,
) -> ResumeMatchResult:
    """Compare stored resume/profile/skills with the opportunity description without fabricating skills."""
    eff_pos = position or (opportunity.position if opportunity else "")
    eff_desc = description or (opportunity.description if opportunity else "")
    jd_text = f"{eff_pos}\n{eff_desc}".strip()

    # Collect user's verified skills & projects from stored DB objects only
    user_skill_set: set[str] = set()
    relevant_projects: list[str] = []
    relevant_experience: list[str] = []

    if resume_version:
        for s in resume_version.extracted_skills or []:
            if s and s.strip():
                user_skill_set.add(s.strip().lower())
        for p in resume_version.extracted_projects or []:
            if p and p.strip():
                relevant_projects.append(p.strip())
        if resume_version.extracted_text:
            for term in _extract_catalog_terms(resume_version.extracted_text):
                user_skill_set.add(term)

    if profile:
        for interest in profile.primary_interests or []:
            if interest and interest.strip():
                user_skill_set.add(interest.strip().lower())
        if profile.flagship_project:
            relevant_projects.append(profile.flagship_project)
        for role in profile.leadership_roles or []:
            if role and role.strip():
                relevant_experience.append(role.strip())

    for sk in tracked_skills or []:
        if sk.user_has_skill and sk.name:
            user_skill_set.add(sk.name.strip().lower())

    # Deduplicate projects preserving order
    relevant_projects = list(dict.fromkeys(relevant_projects))

    is_limited = len((eff_desc or "").strip()) < 30
    jd_terms = _extract_catalog_terms(jd_text)

    if not jd_terms:
        # No explicit technical keywords extracted from JD
        score = 50.0 if (user_skill_set and not is_limited) else 35.0
        suggestions = [
            "Obtain or paste the complete official job description before finalizing resume tailoring."
        ] if is_limited else []
        return ResumeMatchResult(
            match_score=score,
            confidence="Limited" if is_limited else "Low",
            matched_skills=[],
            missing_skills=[],
            relevant_projects=relevant_projects,
            relevant_experience=relevant_experience,
            improvement_suggestions=suggestions,
            evidence=["Limited technical keywords in available opportunity description."],
            is_limited_by_missing_jd=is_limited,
        )

    matched: list[str] = []
    missing: list[str] = []
    for term in jd_terms:
        if any(term in us or us in term for us in user_skill_set):
            matched.append(term)
        else:
            missing.append(term)

    skill_ratio = len(matched) / max(1, len(jd_terms))
    base_score = round(35.0 + 55.0 * skill_ratio, 2)
    if relevant_projects and any(
        k in " ".join(relevant_projects).lower() for k in ("genesis", "agent", "rag", "llm", "ai")
    ):
        base_score = min(100.0, round(base_score + 10.0, 2))

    evidence = [
        f"Matched {len(matched)}/{len(jd_terms)} technical terms from description: {', '.join(matched) or 'none'}."
    ]
    if relevant_projects:
        evidence.append(f"Stored project alignment: {relevant_projects[0][:100]}")

    suggestions: list[str] = []
    if is_limited:
        suggestions.append("Full job description is unavailable; verify remaining requirements on official page.")
    if matched:
        suggestions.append(
            f"Highlight your verified work with {', '.join(matched[:4])} prominently in your resume summary."
        )
    if missing:
        suggestions.append(
            f"Gap notice (do NOT fabricate): opportunity mentions {', '.join(missing[:4])}, which are not marked in your stored skills."
        )

    confidence: ConfidenceLabel
    if is_limited:
        confidence = "Limited"
    elif resume_version is not None and len(jd_terms) >= 3:
        confidence = "High"
    elif len(jd_terms) >= 2:
        confidence = "Medium"
    else:
        confidence = "Low"

    return ResumeMatchResult(
        match_score=base_score,
        confidence=confidence,
        matched_skills=matched,
        missing_skills=missing,
        relevant_projects=relevant_projects,
        relevant_experience=relevant_experience,
        improvement_suggestions=suggestions,
        evidence=evidence,
        is_limited_by_missing_jd=is_limited,
    )
