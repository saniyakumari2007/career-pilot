"""Follow-up eligibility scanner and grounded draft preparation (Milestone 5)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.database.models import Company, Opportunity, Recruiter
from app.database.repositories.networking_repo import (
    create_networking_record,
    list_follow_up_candidates,
    update_networking_record,
)
from app.database.repositories.profile_repo import get_profile
from app.services.linkedin_networking.message_generator import LinkedInMessageGenerator
from app.services.linkedin_networking.schemas import FollowUpCheckResult


def prepare_due_follow_ups(
    session: Session,
    *,
    settings: Settings | None = None,
    as_of: datetime | None = None,
    use_llm: bool = False,
) -> FollowUpCheckResult:
    """Identify manually-sent messages due for follow-up and create non-duplicate drafts."""
    cfg = settings or get_settings()
    candidates = list_follow_up_candidates(session, as_of=as_of)
    profile = get_profile(session)
    generator = LinkedInMessageGenerator(settings=cfg)

    created_drafts = 0
    due_ids: list[str] = []

    for parent in candidates:
        due_ids.append(parent.id)
        if parent.status == "Manually Sent":
            update_networking_record(session, parent.id, status="Follow-up Due")

        if not parent.recruiter_id:
            continue
        recruiter = session.get(Recruiter, parent.recruiter_id)
        if recruiter is None:
            continue
        company = session.get(Company, parent.company_id) if parent.company_id else None
        opportunity = session.get(Opportunity, parent.opportunity_id) if parent.opportunity_id else None

        generated = generator.generate(
            message_type="follow_up",
            recruiter=recruiter,
            company=company,
            opportunity=opportunity,
            profile=profile,
            use_llm=use_llm,
            mock_mode=parent.is_mock,
        )
        create_networking_record(
            session,
            recruiter_id=recruiter.id,
            company_id=parent.company_id,
            opportunity_id=parent.opportunity_id,
            parent_networking_id=parent.id,
            message_type="follow_up",
            public_profile_url=parent.public_profile_url or recruiter.public_profile_url,
            draft_content=generated.content,
            status="Ready for Review",
            approval_status="pending",
            evidence_sources=list(parent.evidence_sources or []),
            notes=f"Follow-up draft prepared for parent message {parent.id}. Manual send required.",
            is_mock=parent.is_mock,
        )
        created_drafts += 1

    return FollowUpCheckResult(
        checked_count=len(candidates),
        due_count=len(due_ids),
        created_drafts=created_drafts,
        skipped_existing=0,
        due_record_ids=due_ids,
    )
