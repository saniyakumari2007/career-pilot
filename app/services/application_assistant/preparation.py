"""Grounded Application Preparation Assistant, Form Field Mapper, and Document Checklist."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config.settings import Settings, get_settings
from app.database.models import Application, Opportunity, ResumeVersion, UserProfile
from app.services.application_assistant.schemas import (
    DocumentRequirement,
    FormFieldMapping,
    PreparationPackage,
    ResumeMatchResult,
)

logger = logging.getLogger(__name__)


def build_default_document_checklist(
    *,
    profile: UserProfile | None,
    resume_version: ResumeVersion | None,
    cover_letter_draft: str = "",
) -> list[DocumentRequirement]:
    """Build a truthful document checklist without fabricating file contents."""
    has_resume = resume_version is not None and bool(resume_version.source_file_path or resume_version.extracted_text)
    has_cgpa = profile is not None and profile.cgpa is not None
    has_github = profile is not None and bool(profile.github_url.strip())
    return [
        DocumentRequirement(
            document_name="Resume",
            required=True,
            available=has_resume,
            verified=bool(resume_version and resume_version.approval_status == "approved"),
            file_reference=resume_version.source_file_path if resume_version else "",
            notes="Select and approve a ResumeVersion before manual submission.",
        ),
        DocumentRequirement(
            document_name="Cover Letter",
            required=False,
            available=bool(cover_letter_draft.strip()),
            verified=False,
            notes="Review and approve cover letter draft if employer requests one.",
        ),
        DocumentRequirement(
            document_name="Academic Transcript",
            required=False,
            available=False,
            verified=False,
            notes="Verify on official portal whether semester grade sheet/transcript upload is required.",
        ),
        DocumentRequirement(
            document_name="CGPA Information",
            required=True,
            available=has_cgpa,
            verified=has_cgpa,
            notes=f"Stored CGPA: {profile.cgpa} ({profile.cgpa_note})" if has_cgpa and profile else "CGPA missing in profile.",
        ),
        DocumentRequirement(
            document_name="GitHub Profile",
            required=False,
            available=has_github,
            verified=has_github,
            file_reference=profile.github_url if profile else "",
            notes="Public GitHub profile link from stored UserProfile.",
        ),
        DocumentRequirement(
            document_name="Portfolio",
            required=False,
            available=False,
            verified=False,
            notes="Optional unless requested by the employer.",
        ),
    ]


def map_application_form_fields(
    *,
    profile: UserProfile | None,
    company_name: str,
    position: str,
) -> list[FormFieldMapping]:
    """Map verified UserProfile data to standard internship application form fields."""
    if profile is None:
        return [
            FormFieldMapping(
                field_name="Full Name",
                suggested_value="[VERIFY: UserProfile missing]",
                source="missing",
                needs_manual_review=True,
                missing=True,
            )
        ]

    return [
        FormFieldMapping(
            field_name="Full Name",
            suggested_value=profile.full_name,
            source="user_profiles.full_name",
        ),
        FormFieldMapping(
            field_name="Email Address",
            suggested_value=profile.email or "[MISSING: Add email in Settings]",
            source="user_profiles.email" if profile.email else "missing",
            needs_manual_review=not bool(profile.email),
            is_sensitive=True,
            missing=not bool(profile.email),
        ),
        FormFieldMapping(
            field_name="University / Institution",
            suggested_value=profile.university,
            source="user_profiles.university",
        ),
        FormFieldMapping(
            field_name="Degree & Branch",
            suggested_value=profile.degree,
            source="user_profiles.degree",
        ),
        FormFieldMapping(
            field_name="Academic Year",
            suggested_value=profile.academic_year,
            source="user_profiles.academic_year",
        ),
        FormFieldMapping(
            field_name="CGPA",
            suggested_value=str(profile.cgpa) if profile.cgpa is not None else "[MISSING: CGPA]",
            source="user_profiles.cgpa" if profile.cgpa is not None else "missing",
            needs_manual_review=profile.cgpa is None,
            is_sensitive=True,
            missing=profile.cgpa is None,
        ),
        FormFieldMapping(
            field_name="GitHub URL",
            suggested_value=profile.github_url or "[MISSING: GitHub URL]",
            source="user_profiles.github_url" if profile.github_url else "missing",
            missing=not bool(profile.github_url),
        ),
        FormFieldMapping(
            field_name="Availability / Preferred Duration",
            suggested_value=f"{profile.target_window} ({profile.preferred_duration})",
            source="user_profiles.target_window",
        ),
        FormFieldMapping(
            field_name="Why are you interested in this role?",
            suggested_value=(
                f"As a {profile.degree} student at {profile.university} building "
                f"{profile.flagship_project or 'GenAI & Agentic AI systems'}, I am eager to contribute "
                f"to {company_name}'s {position} work during {profile.target_window}."
            ),
            source="user_profiles + application",
            needs_manual_review=True,
        ),
    ]


def _build_deterministic_cover_letter(
    *,
    profile: UserProfile | None,
    company_name: str,
    position: str,
    resume_match: ResumeMatchResult,
) -> str:
    sender = profile.full_name if profile and profile.full_name else "Saniya"
    degree = profile.degree if profile else "B.Tech Computer Science Engineering"
    university = profile.university if profile else "VIT-AP University"
    cgpa_str = f" (CGPA {profile.cgpa})" if profile and profile.cgpa is not None else ""
    target_window = profile.target_window if profile else "May–June 2027"
    duration = profile.preferred_duration if profile else "two months"
    project_line = (
        profile.flagship_project
        if profile and profile.flagship_project
        else "GENESIS, a multi-agent scientific discovery and research auditing system"
    )
    matched_str = (
        ", ".join(resume_match.matched_skills[:5])
        if resume_match.matched_skills
        else "Generative AI, Python, and LLM/RAG engineering"
    )
    return (
        f"Dear Hiring Team at {company_name},\n\n"
        f"I am writing to express my interest in the {position} opportunity at {company_name} "
        f"for {target_window} ({duration}). I am currently a {degree} student at {university}{cgpa_str}.\n\n"
        f"My recent work includes building {project_line}, along with hands-on experience in {matched_str}. "
        f"I would welcome the opportunity to contribute to your engineering team.\n\n"
        f"Sincerely,\n{sender}"
    )


def _try_nvidia_cover_letter(
    *,
    settings: Settings,
    profile: UserProfile | None,
    company_name: str,
    position: str,
    opportunity: Opportunity | None,
    resume_match: ResumeMatchResult,
) -> str | None:
    if not settings.nvidia_api_key:
        return None
    facts: dict[str, Any] = {
        "company_name": company_name,
        "position": position,
        "opportunity_description": (opportunity.description[:500] if opportunity else ""),
        "student_name": profile.full_name if profile else "Saniya",
        "university": profile.university if profile else "VIT-AP University",
        "degree": profile.degree if profile else "B.Tech CSE",
        "cgpa": profile.cgpa if profile else None,
        "flagship_project": profile.flagship_project if profile else "GENESIS",
        "matched_skills": resume_match.matched_skills,
        "target_window": profile.target_window if profile else "May-June 2027",
    }
    url = f"{settings.nvidia_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.nvidia_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.nvidia_model,
        "temperature": 0.3,
        "max_tokens": 450,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Write a concise, factual internship cover letter using ONLY the provided facts. "
                    "Never invent work experience, certifications, or metrics."
                ),
            },
            {"role": "user", "content": f"Draft cover letter from these verified facts:\n{facts}"},
        ],
    }
    try:
        with httpx.Client(timeout=settings.discovery_timeout_sec) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            return None
        text = str(choices[0].get("message", {}).get("content", "")).strip()
        return text or None
    except Exception as exc:
        logger.warning("NVIDIA cover letter fallback triggered: %s", type(exc).__name__)
        return None


def prepare_application_package(
    *,
    application: Application,
    opportunity: Opportunity | None,
    profile: UserProfile | None,
    resume_version: ResumeVersion | None,
    resume_match: ResumeMatchResult,
    use_llm: bool = False,
    settings: Settings | None = None,
) -> PreparationPackage:
    """Assemble grounded preparation artifacts for an application."""
    cfg = settings or get_settings()
    cover_mode: str = "deterministic_fallback"
    cover_letter = ""
    if use_llm and cfg.nvidia_api_key:
        llm_letter = _try_nvidia_cover_letter(
            settings=cfg,
            profile=profile,
            company_name=application.company_name,
            position=application.position,
            opportunity=opportunity,
            resume_match=resume_match,
        )
        if llm_letter:
            cover_letter = llm_letter
            cover_mode = "nvidia_llm"

    if not cover_letter:
        cover_letter = _build_deterministic_cover_letter(
            profile=profile,
            company_name=application.company_name,
            position=application.position,
            resume_match=resume_match,
        )

    form_fields = map_application_form_fields(
        profile=profile,
        company_name=application.company_name,
        position=application.position,
    )
    checklist = build_default_document_checklist(
        profile=profile,
        resume_version=resume_version,
        cover_letter_draft=cover_letter,
    )

    verification_items: list[str] = []
    if not application.official_form_url:
        verification_items.append("Official application URL is missing.")
    if application.deadline is None:
        verification_items.append("Application deadline is missing; verify on official portal.")
    for fld in form_fields:
        if fld.needs_manual_review:
            verification_items.append(f"Form field '{fld.field_name}' requires manual review.")

    notes = [
        "All preparation drafts require manual review and explicit approval before submission.",
    ]
    if resume_match.is_limited_by_missing_jd:
        notes.append("Job description was incomplete; resume match confidence is Limited.")

    return PreparationPackage(
        recommended_resume_id=resume_version.id if resume_version else None,
        recommended_resume_label=resume_version.version_label if resume_version else "No ResumeVersion stored yet",
        resume_suggestions=list(resume_match.improvement_suggestions),
        cover_letter_draft=cover_letter,
        cover_letter_mode=cover_mode,  # type: ignore[arg-type]
        form_fields=form_fields,
        relevant_projects=list(resume_match.relevant_projects),
        relevant_skills_summary=", ".join(resume_match.matched_skills) or "Stored profile interests",
        documents_checklist=checklist,
        preparation_notes=notes,
        verification_required_items=verification_items,
    )
