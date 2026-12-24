"""Unit tests for Milestone 6 Application Assistant: migrations, eligibility, resume matching, forms, documents, and status rules."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

from app.database.migrations import ensure_m6_columns
from app.database.models import Opportunity, ResumeVersion, Skill, UserProfile
from app.database.repositories.application_repo import (
    approve_application_for_submission,
    create_application_from_opportunity,
    create_manual_application,
    list_status_history,
    transition_application_status,
)
from app.database.repositories.company_repo import create_company
from app.database.session import dispose_engines, init_db, session_scope
from app.services.application_assistant.eligibility import assess_application_eligibility
from app.services.application_assistant.preparation import (
    build_default_document_checklist,
    map_application_form_fields,
)
from app.services.application_assistant.resume_matcher import match_resume_to_opportunity
from app.utils.security import compute_dedup_key


def _setup_db(tmp_path: Path, name: str) -> str:
    db_path = tmp_path / name
    url = f"sqlite:///{db_path.as_posix()}"
    init_db(database_url=url)
    return url


def test_m6_migration_idempotency(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m6_mig.db")
    engine = create_engine(url)
    try:
        r1 = ensure_m6_columns(engine)
        r2 = ensure_m6_columns(engine)
        r3 = ensure_m6_columns(engine)
        assert r1["added_columns"] == []
        assert r2["added_columns"] == []
        assert r3["added_columns"] == []

        insp = inspect(engine)
        assert insp.has_table("application_status_history")
        app_cols = {c["name"] for c in insp.get_columns("applications")}
        for col in (
            "source_url",
            "source_type",
            "approval_status",
            "eligibility_status",
            "eligibility_details",
            "resume_match_score",
            "resume_match_details",
            "cover_letter_draft",
            "preparation_package",
            "documents_checklist",
            "reminder_sent_offsets",
            "is_mock",
        ):
            assert col in app_cols
    finally:
        engine.dispose()
        dispose_engines()


def test_application_dedup_status_history_and_approval_safeguard(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m6_repo.db")
    try:
        with session_scope(url) as session:
            comp = create_company(session, name="Aurora AI")
            opp = Opportunity(
                dedup_key=compute_dedup_key("opp", "aurora", "genai-intern"),
                company_id=comp.id,
                company_name="Aurora AI",
                position="GenAI Intern",
                official_apply_url="https://aurora.example.test/apply",
                source_url="https://aurora.example.test/apply",
                deadline=date(2027, 4, 15),
            )
            session.add(opp)
            session.flush()

            a1, c1 = create_application_from_opportunity(session, opp)
            a2, c2 = create_application_from_opportunity(session, opp)
            assert c1 is True
            assert c2 is False
            assert a1.id == a2.id
            assert a1.company_id == comp.id

            # Invalid transition rejected
            with pytest.raises(ValueError, match="Invalid status transition"):
                transition_application_status(session, a1.id, "Offer")

            # Cannot submit from Preparing without Ready for Review + approval + explicit confirmation
            transition_application_status(session, a1.id, "Preparing")
            transition_application_status(session, a1.id, "Ready for Review")

            with pytest.raises(PermissionError, match="explicit user confirmation"):
                transition_application_status(session, a1.id, "Submitted", user_confirmed_submission=False)

            with pytest.raises(PermissionError, match="approval_status"):
                transition_application_status(session, a1.id, "Submitted", user_confirmed_submission=True)

            approve_application_for_submission(session, a1.id)
            transition_application_status(
                session,
                a1.id,
                "Submitted",
                user_confirmed_submission=True,
                confirmation_details="Submitted on portal ref #123",
            )
            assert a1.status == "Submitted"
            assert a1.submitted_at is not None

            hist = list_status_history(session, a1.id)
            assert [h.to_status for h in hist] == ["Saved", "Preparing", "Ready for Review", "Submitted"]

            # Manual creation cannot bypass Submitted safeguard
            with pytest.raises(ValueError, match="Submitted"):
                create_manual_application(
                    session,
                    company_name="Manual Corp",
                    position="ML Intern",
                    initial_status="Submitted",
                )
    finally:
        dispose_engines()


def test_eligibility_conservative_missing_and_ineligible() -> None:
    profile = UserProfile(
        full_name="Saniya",
        degree="B.Tech Computer Science Engineering",
        university="VIT-AP University",
        academic_year="Second year progressing towards third year",
        cgpa=9.0,
        primary_interests=["Generative AI", "Python"],
    )

    # Missing info -> Needs Verification (never assumes Eligible)
    missing_res = assess_application_eligibility(
        eligibility_text="Open to students.",
        description="Summer internship.",
        profile=profile,
    )
    assert missing_res.result == "Needs Verification"
    assert len(missing_res.missing_information) > 0

    # Explicit PhD only -> Ineligible
    phd_res = assess_application_eligibility(
        eligibility_text="PhD only. Must have minimum 2+ years experience.",
        description="Research role.",
        profile=profile,
    )
    assert phd_res.result == "Ineligible"

    # Explicit B.Tech 2nd/3rd year CSE + CGPA 8.0 + 2 months + May-June 2027 + Noida -> Eligible
    good_res = assess_application_eligibility(
        eligibility_text="Currently enrolled in B.Tech CSE (2nd or 3rd year). Minimum CGPA 8.0.",
        description="2 months paid Generative AI internship in Noida for May-June 2027.",
        location="Noida",
        duration="2 months",
        source_url="https://example.test/intern",
        profile=profile,
    )
    assert good_res.result == "Eligible"
    assert good_res.confidence == "High"


def test_resume_matching_separates_suitability_and_limited_jd() -> None:
    profile = UserProfile(
        full_name="Saniya",
        degree="B.Tech CSE",
        university="VIT-AP University",
        academic_year="2nd Year",
        primary_interests=["Generative AI", "Python", "RAG", "LangGraph"],
        flagship_project="GENESIS multi-agent scientific discovery system",
        leadership_roles=["Co-Lead of Generative AI"],
    )
    resume = ResumeVersion(
        version_label="v1-genai",
        extracted_skills=["Python", "LangGraph", "RAG", "LLM"],
        extracted_projects=["GENESIS"],
        approval_status="approved",
        source_file_path="resumes/v1.pdf",
    )
    skills = [Skill(name="PyTorch", user_has_skill=False)]

    # Full JD
    full_match = match_resume_to_opportunity(
        position="Agentic AI & RAG Intern",
        description="Build multi-agent LLM and RAG pipelines in Python using LangGraph and Docker.",
        profile=profile,
        resume_version=resume,
        tracked_skills=skills,
    )
    assert full_match.is_limited_by_missing_jd is False
    assert full_match.confidence == "High"
    assert "python" in full_match.matched_skills
    assert "docker" in full_match.missing_skills

    # Missing JD -> Limited confidence
    limited_match = match_resume_to_opportunity(
        position="AI Intern",
        description="TBD",
        profile=profile,
        resume_version=resume,
    )
    assert limited_match.is_limited_by_missing_jd is True
    assert limited_match.confidence == "Limited"


def test_form_mapping_and_document_checklist_truthfulness() -> None:
    profile = UserProfile(
        full_name="Saniya",
        degree="B.Tech CSE",
        university="VIT-AP University",
        academic_year="2nd Year",
        cgpa=9.0,
        cgpa_note="First-year CGPA",
        github_url="https://github.com/saniyakumari2007",
        email="",  # intentionally missing
    )
    fields = map_application_form_fields(
        profile=profile, company_name="Example AI", position="GenAI Intern"
    )
    email_field = next(f for f in fields if f.field_name == "Email Address")
    assert email_field.missing is True
    assert email_field.is_sensitive is True
    assert email_field.needs_manual_review is True

    checklist = build_default_document_checklist(
        profile=profile, resume_version=None, cover_letter_draft=""
    )
    resume_doc = next(d for d in checklist if d.document_name == "Resume")
    assert resume_doc.required is True
    assert resume_doc.available is False
    assert resume_doc.verified is False
