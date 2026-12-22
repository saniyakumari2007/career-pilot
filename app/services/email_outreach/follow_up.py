"""Follow-up Assistant checking thread replies, intervals, and duplicate prevention."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.database.models import EmailRecord
from app.database.repositories.company_repo import get_company_by_id
from app.database.repositories.email_repo import (
    create_email_record,
    list_follow_up_candidates,
    update_email_record,
)
from app.database.repositories.opportunity_repo import list_opportunities
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.recruiter_repo import get_recruiter_by_id
from app.services.email_outreach.email_generator import generate_template_email
from app.services.email_outreach.gmail_client import GmailClient


def sync_thread_replies(
    session: Session,
    email_record: EmailRecord,
    gmail_client: GmailClient,
    *,
    user_email: str = "",
) -> bool:
    """Inspect Gmail thread for a real inbound reply; returns True if reply detected."""
    if not email_record.gmail_thread_id:
        return False
    messages = gmail_client.get_thread_messages(email_record.gmail_thread_id)
    user_lower = user_email.strip().lower()
    inbound = [
        m
        for m in messages
        if not m.is_sent_by_user and (not user_lower or user_lower not in m.sender.lower())
    ]
    if not inbound:
        return False

    update_email_record(
        session,
        email_record.id,
        {
            "status": "Replied",
            "reply_received_at": datetime.now(timezone.utc),
            "follow_up_eligible": False,
        },
    )
    return True


def prepare_follow_up_draft(
    session: Session,
    parent_email: EmailRecord,
    *,
    gmail_client: GmailClient | None = None,
    user_email: str = "",
    min_interval_days: int = 7,
    now_utc: datetime | None = None,
) -> EmailRecord | None:
    """Create a polite follow-up draft ONLY if eligible, past interval, and no reply arrived."""
    if parent_email.status not in ("Sent", "Follow-up Due") or not parent_email.follow_up_eligible:
        return None
    if parent_email.reply_received_at is not None:
        return None

    # If authorized Gmail client is provided, check live thread before drafting follow-up
    if gmail_client is not None and parent_email.gmail_thread_id:
        if sync_thread_replies(session, parent_email, gmail_client, user_email=user_email):
            return None

    eligible_ids = {
        r.id
        for r in list_follow_up_candidates(
            session, now_utc=now_utc, min_interval_days=min_interval_days
        )
    }
    if parent_email.id not in eligible_ids:
        return None

    profile_row = get_profile(session)
    profile = {
        "full_name": profile_row.full_name,
        "degree": profile_row.degree,
        "university": profile_row.university,
        "academic_year": profile_row.academic_year,
        "cgpa": profile_row.cgpa,
        "primary_interests": list(profile_row.primary_interests or []),
        "target_window": profile_row.target_window,
        "preferred_duration": profile_row.preferred_duration,
    }
    comp = get_company_by_id(session, parent_email.company_id) if parent_email.company_id else None
    rec = get_recruiter_by_id(session, parent_email.recruiter_id) if parent_email.recruiter_id else None
    opp = None
    if parent_email.opportunity_id:
        matches = [o for o in list_opportunities(session, limit=500) if o.id == parent_email.opportunity_id]
        opp = matches[0] if matches else None

    draft = generate_template_email(
        email_type="application_follow_up",
        profile=profile,
        company={"name": comp.name} if comp else None,
        recruiter={"name": rec.name, "role": rec.role} if rec else None,
        opportunity={"position": opp.position} if opp else None,
        recipient_email=parent_email.recipient,
        recipient_source=parent_email.recipient_source,
    )
    return create_email_record(
        session,
        email_type="application_follow_up",
        recipient=parent_email.recipient,
        subject=draft.subject,
        body=draft.body,
        company_id=parent_email.company_id,
        opportunity_id=parent_email.opportunity_id,
        recruiter_id=parent_email.recruiter_id,
        parent_email_id=parent_email.id,
        status="Draft Generated",
        approval_status="pending",
        recipient_source=parent_email.recipient_source,
        follow_up_eligible=False,  # Follow-up itself does not auto-chain another follow-up
        notes=f"Follow-up generated for parent email {parent_email.id}.",
    )
