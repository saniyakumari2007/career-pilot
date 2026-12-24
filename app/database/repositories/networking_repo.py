"""Repository for persistent LinkedIn NetworkingHistory records, approval, and follow-ups."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import desc, exists, or_, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    NETWORKING_CATEGORIES,
    NETWORKING_STATUSES,
    Company,
    NetworkingHistory,
    Opportunity,
    Recruiter,
)
from app.utils.security import compute_dedup_key

EDITABLE_NETWORKING_FIELDS: frozenset[str] = frozenset(
    {
        "company_id",
        "recruiter_id",
        "opportunity_id",
        "parent_networking_id",
        "platform",
        "message_type",
        "public_profile_url",
        "draft_content",
        "status",
        "approval_status",
        "follow_up_eligible",
        "follow_up_due_at",
        "manually_sent_at",
        "reply_received_at",
        "interacted_at",
        "evidence_sources",
        "notes",
    }
)


def build_networking_dedup_key(
    *,
    recruiter_id: str | None,
    company_id: str | None,
    opportunity_id: str | None,
    message_type: str,
    parent_networking_id: str | None = None,
) -> str:
    """Build deterministic deduplication key for a networking draft or interaction."""
    return compute_dedup_key(
        "linkedin",
        (recruiter_id or "").strip(),
        (company_id or "").strip(),
        (opportunity_id or "").strip(),
        (message_type or "connection_request").strip().lower(),
        (parent_networking_id or "").strip(),
    )


def _validate_company_consistency(
    session: Session,
    *,
    recruiter_id: str | None,
    company_id: str | None,
    opportunity_id: str | None,
) -> str | None:
    """Ensure recruiter, opportunity, and company do not create cross-company mismatches."""
    resolved_company_id = company_id
    if recruiter_id:
        recruiter = session.get(Recruiter, recruiter_id)
        if recruiter is None:
            raise ValueError(f"Recruiter '{recruiter_id}' does not exist.")
        if recruiter.company_id:
            if resolved_company_id and recruiter.company_id != resolved_company_id:
                raise ValueError("Recruiter belongs to a different company than the specified company_id.")
            resolved_company_id = recruiter.company_id

    if opportunity_id:
        opportunity = session.get(Opportunity, opportunity_id)
        if opportunity is None:
            raise ValueError(f"Opportunity '{opportunity_id}' does not exist.")
        if opportunity.company_id:
            if resolved_company_id and opportunity.company_id != resolved_company_id:
                raise ValueError("Opportunity belongs to a different company than the recruiter/company.")
            if not resolved_company_id:
                resolved_company_id = opportunity.company_id

    if resolved_company_id and session.get(Company, resolved_company_id) is None:
        raise ValueError(f"Company '{resolved_company_id}' does not exist.")

    return resolved_company_id


def create_networking_record(
    session: Session,
    *,
    recruiter_id: str | None = None,
    company_id: str | None = None,
    opportunity_id: str | None = None,
    parent_networking_id: str | None = None,
    platform: str = "LinkedIn",
    message_type: str = "connection_request",
    public_profile_url: str | None = None,
    draft_content: str = "",
    status: str = "Ready for Review",
    approval_status: str = "pending",
    follow_up_eligible: bool = False,
    follow_up_due_at: datetime | None = None,
    evidence_sources: list[str] | None = None,
    notes: str = "",
    is_mock: bool = False,
    dedup_key: str | None = None,
) -> NetworkingHistory:
    """Create or return an existing deduplicated NetworkingHistory record."""
    if message_type not in NETWORKING_CATEGORIES:
        raise ValueError(f"Unsupported message_type '{message_type}'.")
    if status not in NETWORKING_STATUSES:
        raise ValueError(f"Unsupported status '{status}'.")

    resolved_company_id = _validate_company_consistency(
        session,
        recruiter_id=recruiter_id,
        company_id=company_id,
        opportunity_id=opportunity_id,
    )

    if not public_profile_url and recruiter_id:
        rec = session.get(Recruiter, recruiter_id)
        if rec is not None:
            public_profile_url = rec.public_profile_url

    key = dedup_key or build_networking_dedup_key(
        recruiter_id=recruiter_id,
        company_id=resolved_company_id,
        opportunity_id=opportunity_id,
        message_type=message_type,
        parent_networking_id=parent_networking_id,
    )

    existing = get_networking_by_dedup_key(session, key)
    if existing is not None:
        return existing

    record = NetworkingHistory(
        dedup_key=key,
        company_id=resolved_company_id,
        recruiter_id=recruiter_id,
        opportunity_id=opportunity_id,
        parent_networking_id=parent_networking_id,
        platform=platform,
        message_type=message_type,
        public_profile_url=public_profile_url,
        draft_content=draft_content,
        status=status,
        approval_status=approval_status,
        follow_up_eligible=follow_up_eligible,
        follow_up_due_at=follow_up_due_at,
        evidence_sources=list(evidence_sources or []),
        notes=notes,
        is_mock=is_mock,
    )
    session.add(record)
    session.flush()
    return record


def get_networking_by_id(session: Session, record_id: str) -> NetworkingHistory | None:
    """Fetch a NetworkingHistory record by primary key."""
    return session.get(NetworkingHistory, record_id)


def get_networking_by_dedup_key(session: Session, dedup_key: str) -> NetworkingHistory | None:
    """Fetch a NetworkingHistory record by deterministic dedup_key."""
    return session.scalar(
        select(NetworkingHistory).where(NetworkingHistory.dedup_key == dedup_key)
    )


def list_networking_records(
    session: Session,
    *,
    status: str | None = None,
    message_type: str | None = None,
    company_id: str | None = None,
    recruiter_id: str | None = None,
    opportunity_id: str | None = None,
    search_query: str | None = None,
    limit: int = 100,
) -> list[NetworkingHistory]:
    """List NetworkingHistory records ordered by most recently updated."""
    stmt = select(NetworkingHistory).order_by(desc(NetworkingHistory.updated_at))
    if status:
        stmt = stmt.where(NetworkingHistory.status == status)
    if message_type:
        stmt = stmt.where(NetworkingHistory.message_type == message_type)
    if company_id:
        stmt = stmt.where(NetworkingHistory.company_id == company_id)
    if recruiter_id:
        stmt = stmt.where(NetworkingHistory.recruiter_id == recruiter_id)
    if opportunity_id:
        stmt = stmt.where(NetworkingHistory.opportunity_id == opportunity_id)
    if search_query and search_query.strip():
        pattern = f"%{search_query.strip()}%"
        stmt = stmt.where(
            or_(
                NetworkingHistory.draft_content.ilike(pattern),
                NetworkingHistory.notes.ilike(pattern),
                NetworkingHistory.message_type.ilike(pattern),
            )
        )
    stmt = stmt.limit(max(1, min(limit, 500)))
    return list(session.scalars(stmt).all())


def update_networking_record(
    session: Session,
    record_id: str,
    **updates: Any,
) -> NetworkingHistory:
    """Update whitelisted fields on a NetworkingHistory record."""
    record = get_networking_by_id(session, record_id)
    if record is None:
        raise ValueError(f"NetworkingHistory '{record_id}' not found.")

    if "status" in updates and updates["status"] not in NETWORKING_STATUSES:
        raise ValueError(f"Unsupported status '{updates['status']}'.")
    if "message_type" in updates and updates["message_type"] not in NETWORKING_CATEGORIES:
        raise ValueError(f"Unsupported message_type '{updates['message_type']}'.")

    for field_name, value in updates.items():
        if field_name in EDITABLE_NETWORKING_FIELDS:
            setattr(record, field_name, value)

    session.flush()
    return record


def approve_networking_record(
    session: Session,
    record_id: str,
    *,
    notes: str = "",
) -> NetworkingHistory:
    """Mark a networking message draft as explicitly approved by the user."""
    record = get_networking_by_id(session, record_id)
    if record is None:
        raise ValueError(f"NetworkingHistory '{record_id}' not found.")
    record.approval_status = "approved"
    if record.status in ("Identified", "Draft", "Message Generated", "Ready for Review"):
        record.status = "Approved"
    if notes:
        record.notes = f"{record.notes}\n{notes}".strip() if record.notes else notes
    session.flush()
    return record


def mark_manually_sent(
    session: Session,
    record_id: str,
    *,
    sent_at: datetime | None = None,
    followup_interval_days: int = 7,
    notes: str = "",
) -> NetworkingHistory:
    """Record explicit user confirmation that a message was manually sent on LinkedIn."""
    record = get_networking_by_id(session, record_id)
    if record is None:
        raise ValueError(f"NetworkingHistory '{record_id}' not found.")

    now = sent_at or utc_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    record.approval_status = "approved"
    record.status = "Manually Sent"
    record.manually_sent_at = now
    record.interacted_at = now
    if record.message_type != "follow_up":
        record.follow_up_eligible = True
        record.follow_up_due_at = now + timedelta(days=max(1, followup_interval_days))
    if notes:
        record.notes = f"{record.notes}\n{notes}".strip() if record.notes else notes
    session.flush()
    return record


def mark_connected(
    session: Session,
    record_id: str,
    *,
    notes: str = "",
) -> NetworkingHistory:
    """Record that the user confirmed a LinkedIn connection was accepted."""
    record = get_networking_by_id(session, record_id)
    if record is None:
        raise ValueError(f"NetworkingHistory '{record_id}' not found.")
    record.status = "Connected"
    record.interacted_at = utc_now()
    if notes:
        record.notes = f"{record.notes}\n{notes}".strip() if record.notes else notes
    session.flush()
    return record


def mark_replied(
    session: Session,
    record_id: str,
    *,
    reply_at: datetime | None = None,
    notes: str = "",
) -> NetworkingHistory:
    """Record that the user confirmed a reply was received, cancelling follow-up due state."""
    record = get_networking_by_id(session, record_id)
    if record is None:
        raise ValueError(f"NetworkingHistory '{record_id}' not found.")
    now = reply_at or utc_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    record.status = "Replied"
    record.reply_received_at = now
    record.interacted_at = now
    record.follow_up_eligible = False
    record.follow_up_due_at = None
    if notes:
        record.notes = f"{record.notes}\n{notes}".strip() if record.notes else notes
    session.flush()
    return record


def has_child_follow_up(session: Session, parent_id: str) -> bool:
    """Return True if a follow-up draft/record already exists for the given parent."""
    stmt = select(
        exists().where(NetworkingHistory.parent_networking_id == parent_id)
    )
    return bool(session.scalar(stmt))


def list_follow_up_candidates(
    session: Session,
    *,
    as_of: datetime | None = None,
) -> list[NetworkingHistory]:
    """Return manually-sent records whose follow-up interval has elapsed without a reply or existing follow-up."""
    now = as_of or utc_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    stmt = (
        select(NetworkingHistory)
        .where(
            NetworkingHistory.status.in_(("Manually Sent", "Follow-up Due")),
            NetworkingHistory.follow_up_eligible.is_(True),
            NetworkingHistory.reply_received_at.is_(None),
            NetworkingHistory.follow_up_due_at.is_not(None),
            NetworkingHistory.follow_up_due_at <= now,
        )
        .order_by(NetworkingHistory.follow_up_due_at.asc())
    )
    candidates = list(session.scalars(stmt).all())
    return [c for c in candidates if not has_child_follow_up(session, c.id)]


def delete_networking_record(session: Session, record_id: str) -> bool:
    """Delete a NetworkingHistory record by ID."""
    record = get_networking_by_id(session, record_id)
    if record is None:
        return False
    session.delete(record)
    session.flush()
    return True
