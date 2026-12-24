"""Milestone 6 Intelligent Application Assistant orchestration pipeline."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.models import (
    Application,
    Company,
    Opportunity,
    Recruiter,
    RecruiterOpportunityLink,
    ResumeVersion,
    Skill,
)
from app.database.repositories.activity_repo import record_approval_request
from app.database.repositories.application_repo import (
    create_application_from_opportunity,
    create_manual_application,
    transition_application_status,
    update_application_fields,
)
from app.database.repositories.profile_repo import get_profile
from app.logging_system.activity_logger import ActivityLogger
from app.services.application_assistant.eligibility import assess_application_eligibility
from app.services.application_assistant.preparation import prepare_application_package
from app.services.application_assistant.resume_matcher import match_resume_to_opportunity
from app.services.application_assistant.schemas import ApplicationWorkflowResult


class ApplicationAssistantEngine:
    """Coordinates eligibility, resume matching, preparation, and human-approval gating."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._logger = activity_logger or ActivityLogger()

    def prepare_from_opportunity(
        self,
        session: Session,
        opportunity_id: str,
        *,
        resume_version_id: str | None = None,
        use_llm: bool = False,
        is_mock: bool = False,
        ignore_pause: bool = False,
    ) -> ApplicationWorkflowResult:
        """Create/reuse an Application for an Opportunity and prepare its complete grounded package."""
        if not ignore_pause and is_system_paused(session):
            raise RuntimeError("System is currently paused. Resume before preparing applications.")

        opp = session.get(Opportunity, opportunity_id)
        if opp is None:
            raise ValueError(f"Opportunity '{opportunity_id}' not found.")

        app_row, created = create_application_from_opportunity(
            session, opp, initial_status="Saved", is_mock=is_mock
        )
        return self._run_preparation_flow(
            session,
            app_row=app_row,
            opportunity=opp,
            created=created,
            resume_version_id=resume_version_id,
            use_llm=use_llm,
        )

    def prepare_manual_application(
        self,
        session: Session,
        *,
        company_name: str,
        position: str,
        official_form_url: str = "",
        source_url: str = "",
        deadline: date | None = None,
        description: str = "",
        eligibility_text: str = "",
        location: str = "",
        duration: str = "",
        company_id: str | None = None,
        resume_version_id: str | None = None,
        use_llm: bool = False,
        is_mock: bool = False,
        ignore_pause: bool = False,
    ) -> ApplicationWorkflowResult:
        """Create a manual Application record and run eligibility, matching, and preparation."""
        if not ignore_pause and is_system_paused(session):
            raise RuntimeError("System is currently paused. Resume before preparing applications.")

        app_row, created = create_manual_application(
            session,
            company_name=company_name,
            position=position,
            official_form_url=official_form_url,
            source_url=source_url,
            deadline=deadline,
            company_id=company_id,
            initial_status="Saved",
            is_mock=is_mock,
        )
        return self._run_preparation_flow(
            session,
            app_row=app_row,
            opportunity=None,
            created=created,
            resume_version_id=resume_version_id,
            use_llm=use_llm,
            manual_description=description,
            manual_eligibility=eligibility_text,
            manual_location=location,
            manual_duration=duration,
        )

    def _run_preparation_flow(
        self,
        session: Session,
        *,
        app_row: Application,
        opportunity: Opportunity | None,
        created: bool,
        resume_version_id: str | None,
        use_llm: bool,
        manual_description: str = "",
        manual_eligibility: str = "",
        manual_location: str = "",
        manual_duration: str = "",
    ) -> ApplicationWorkflowResult:
        profile = get_profile(session)
        resume_ver: ResumeVersion | None = None
        if resume_version_id:
            resume_ver = session.get(ResumeVersion, resume_version_id)
        elif app_row.resume_version_id:
            resume_ver = session.get(ResumeVersion, app_row.resume_version_id)
        else:
            resume_ver = session.scalar(
                select(ResumeVersion).order_by(ResumeVersion.is_base.desc(), ResumeVersion.updated_at.desc())
            )

        skills = list(session.scalars(select(Skill)).all())

        eligibility = assess_application_eligibility(
            opportunity=opportunity,
            eligibility_text=manual_eligibility,
            description=manual_description,
            location=manual_location,
            duration=manual_duration,
            source_url=app_row.official_form_url or app_row.source_url,
            profile=profile,
        )

        resume_match = match_resume_to_opportunity(
            opportunity=opportunity,
            position=app_row.position,
            description=manual_description,
            profile=profile,
            resume_version=resume_ver,
            tracked_skills=skills,
        )

        package = prepare_application_package(
            application=app_row,
            opportunity=opportunity,
            profile=profile,
            resume_version=resume_ver,
            resume_match=resume_match,
            use_llm=use_llm,
            settings=self._settings,
        )

        prepared_answers = {
            f.field_name: f.suggested_value for f in package.form_fields
        }
        elig_db_status = {
            "Eligible": "eligible",
            "Ineligible": "ineligible",
            "Needs Verification": "needs_verification",
        }[eligibility.result]

        update_application_fields(
            session,
            app_row.id,
            resume_version_id=resume_ver.id if resume_ver else None,
            eligibility_status=elig_db_status,
            eligibility_details=eligibility.model_dump(mode="json"),
            resume_match_score=resume_match.match_score,
            resume_match_details=resume_match.model_dump(mode="json"),
            cover_letter_draft=package.cover_letter_draft,
            prepared_answers=prepared_answers,
            preparation_package=package.model_dump(mode="json"),
            documents_checklist=[d.model_dump(mode="json") for d in package.documents_checklist],
        )

        if app_row.status in ("Saved", "Discovered", "Researching"):
            transition_application_status(
                session,
                app_row.id,
                "Preparing",
                changed_by="application_assistant",
                reason="Eligibility, resume match, and preparation package generated.",
            )

        if created:
            record_approval_request(
                session,
                action_type="application_submission",
                agent_name="application_assistant",
                title=f"Approve application: {app_row.company_name} — {app_row.position}",
                summary=f"Review & approve application package for {app_row.company_name} — {app_row.position}",
                payload_preview={
                    "eligibility": eligibility.result,
                    "resume_match_score": resume_match.match_score,
                    "official_form_url": app_row.official_form_url,
                },
                target_table="applications",
                target_id=app_row.id,
            )

        exec_row = self._logger.log_action(
            session,
            agent_name="application_assistant",
            task_description=f"Prepared application package for {app_row.company_name} — {app_row.position}",
            execution_status="success",
            input_reference=app_row.id,
            output_summary=(
                f"status={app_row.status}, eligibility={eligibility.result}, "
                f"resume_match={resume_match.match_score:.1f}"
            ),
        )

        return ApplicationWorkflowResult(
            application_id=app_row.id,
            created=created,
            status=app_row.status,
            eligibility=eligibility,
            resume_match=resume_match,
            preparation=package,
            activity_execution_id=exec_row.id,
        )


def get_application_research_context(
    session: Session,
    application: Application,
) -> dict[str, Any]:
    """Assemble linked Opportunity, Company, and verified Recruiter context without re-scraping."""
    opportunity = (
        session.get(Opportunity, application.opportunity_id)
        if application.opportunity_id
        else None
    )
    company = (
        session.get(Company, application.company_id)
        if application.company_id
        else None
    )
    links: list[RecruiterOpportunityLink] = []
    recruiters: list[Recruiter] = []
    if opportunity is not None:
        links = list(
            session.scalars(
                select(RecruiterOpportunityLink).where(
                    RecruiterOpportunityLink.opportunity_id == opportunity.id
                )
            ).all()
        )
        rec_ids = [lnk.recruiter_id for lnk in links]
        if rec_ids:
            recruiters = list(
                session.scalars(select(Recruiter).where(Recruiter.id.in_(rec_ids))).all()
            )
    return {
        "opportunity": opportunity,
        "company": company,
        "links": links,
        "recruiters": recruiters,
    }
