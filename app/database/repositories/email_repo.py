"""Repository for persistent EmailRecord outreach tracking, deduplication, and follow-ups."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    EMAIL_OUTREACH_CATEGORIES,
    EMAIL_STATUSES,
    Company,
    EmailRecord,
    Opportunity,
    Recruiter,
)
from app.utils.security import compute_dedup_key

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

EDITABLE_EMAIL_FIELDS: frozenset[str] = frozenset(
    {
        "gmail_draft_id",
        "gmail_message_id",
        "gmail_thread_id",
        "recipient",
        "subject",
        "body",
        "status",
        "approval_status",
        "sent_at",
        "follow_up_eligible",
        "follow_up_due_at",
        "reply_received_at",
        "recipient_source",
        "notes",
    }
)


def is_valid_email_address(email: str | None) -> bool:
    """Validate basic RFC-style email format (rejects empty strings and placeholders)."""
    raw = (email or "").strip()
    if not raw:
        return False
    return bool(_EMAIL_RE.fullmatch(raw))


def build_email_dedup_key(
    *,
    email_type: str,
    recipient: str,
    company_id: str | None = None,
    opportunity_id: str | None = None,
    recruiter_id: str | None = None,
    parent_email_id: str | None = None,
) -> str:
    """Deterministic SHA-256 deduplication key preventing duplicate outreach drafts."""
    return compute_dedup_key(
        "email",
        email_type.strip().lower(),
        recipient.strip().lower(),
        company_id or "",
        opportunity_id or "",
        recruiter_id or "",
        parent_email_id or "",
    )


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_email_payload(session: Session, data: dict[str, Any]) -> None:
    if "status" in data and data["status"] is not None:
        if data["status"] not in EMAIL_STATUSES:
            raise ValueError(
                f"Invalid email status '{data['status']}'. Allowed: {', '.join(EMAIL_STATUSES)}."
            )
    if "email_type" in data and data["email_type"] is not None:
        if data["email_type"] not in EMAIL_OUTREACH_CATEGORIES:
            raise ValueError(
                f"Invalid email_type '{data['email_type']}'. Allowed: {', '.join(EMAIL_OUTREACH_CATEGORIES)}."
            )
    if "recipient" in data and data["recipient"]:
        if not is_valid_email_address(str(data["recipient"])):
            raise ValueError(f"Invalid recipient email address: {data['recipient']}")
    if data.get("company_id") and session.get(Company, data["company_id"]) is None:
        raise ValueError(f"Referenced company_id does not exist: {data['company_id']}")
    if data.get("opportunity_id") and session.get(Opportunity, data["opportunity_id"]) is None:
        raise ValueError(f"Referenced opportunity_id does not exist: {data['opportunity_id']}")
    if data.get("recruiter_id") and session.get(Recruiter, data["recruiter_id"]) is None:
        raise ValueError(f"Referenced recruiter_id does not exist: {data['recruiter_id']}")
    for dt_field in ("sent_at", "follow_up_due_at", "reply_received_at"):
        if dt_field in data:
            data[dt_field] = _ensure_utc(data[dt_field])


def create_email_record(
    session: Session,
    *,
    email_type: str,
    recipient: str,
    subject: str,
    body: str,
    company_id: str | None = None,
    opportunity_id: str | None = None,
    recruiter_id: str | None = None,
    parent_email_id: str | None = None,
    direction: Literal["outbound", "inbound"] = "outbound",
    status: str = "Draft Generated",
    approval_status: str = "pending",
    recipient_source: str = "",
    follow_up_eligible: bool = True,
    notes: str = "",
    is_mock: bool = False,
    dedup_key: str | None = None,
) -> EmailRecord:
    """Create a persistent EmailRecord while preventing duplicate active drafts."""
    clean_recipient = (recipient or "").strip()
    if direction == "outbound" and clean_recipient and not is_valid_email_address(clean_recipient):
        raise ValueError(f"Invalid recipient email address: {clean_recipient}")

    dk = dedup_key or build_email_dedup_key(
        email_type=email_type,
        recipient=clean_recipient,
        company_id=company_id,
        opportunity_id=opportunity_id,
        recruiter_id=recruiter_id,
        parent_email_id=parent_email_id,
    )
    existing = get_email_by_dedup_key(session, dk)
    if existing is not None and existing.status != "Cancelled":
        raise ValueError(
            f"Duplicate outreach email record already exists (id={existing.id}, status={existing.status})."
        )

    payload: dict[str, Any] = {
        "dedup_key": dk,
        "company_id": company_id,
        "opportunity_id": opportunity_id,
        "recruiter_id": recruiter_id,
        "parent_email_id": parent_email_id,
        "direction": direction,
        "email_type": email_type,
        "recipient": clean_recipient,
        "subject": subject.strip(),
        "body": body.strip(),
        "status": status,
        "approval_status": approval_status,
        "recipient_source": recipient_source.strip(),
        "follow_up_eligible": bool(follow_up_eligible),
        "notes": notes.strip(),
        "is_mock": bool(is_mock),
    }
    _validate_email_payload(session, payload)
    record = EmailRecord(**payload)
    session.add(record)
    session.flush()
    return record


def get_email_by_id(session: Session, email_id: str) -> EmailRecord | None:
    return session.get(EmailRecord, email_id)


def get_email_by_dedup_key(session: Session, dedup_key: str) -> EmailRecord | None:
    return session.scalar(select(EmailRecord).where(EmailRecord.dedup_key == dedup_key))


def list_email_records(
    session: Session,
    *,
    status: str | None = None,
    email_type: str | None = None,
    approval_status: str | None = None,
    company_id: str | None = None,
    recruiter_id: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[EmailRecord]:
    stmt = select(EmailRecord)
    if status and status != "All":
        stmt = stmt.where(EmailRecord.status == status)
    if email_type and email_type != "All":
        stmt = stmt.where(EmailRecord.email_type == email_type)
    if approval_status and approval_status != "All":
        stmt = stmt.where(EmailRecord.approval_status == approval_status)
    if company_id:
        stmt = stmt.where(EmailRecord.company_id == company_id)
    if recruiter_id:
        stmt = stmt.where(EmailRecord.recruiter_id == recruiter_id)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            EmailRecord.recipient.ilike(pat)
            | EmailRecord.subject.ilike(pat)
            | EmailRecord.body.ilike(pat)
        )
    stmt = stmt.order_by(desc(EmailRecord.updated_at), desc(EmailRecord.created_at)).limit(limit).offset(offset)
    return list(session.scalars(stmt).all())


def update_email_record(
    session: Session,
    email_id: str,
    updates: dict[str, Any],
) -> EmailRecord | None:
    row = get_email_by_id(session, email_id)
    if row is None:
        return None
    clean = {k: v for k, v in updates.items() if k in EDITABLE_EMAIL_FIELDS}
    _validate_email_payload(session, clean)
    for k, v in clean.items():
        setattr(row, k, v)
    session.flush()
    return row


def mark_email_sent_with_evidence(
    session: Session,
    email_id: str,
    *,
    gmail_message_id: str,
    gmail_thread_id: str = "",
    sent_at: datetime | None = None,
    follow_up_after_days: int = 7,
) -> EmailRecord | None:
    """Mark an email as Sent ONLY when verified Gmail message evidence is supplied."""
    if not (gmail_message_id or "").strip():
        raise ValueError("Cannot mark email as Sent without verified gmail_message_id evidence.")
    sent_ts = _ensure_utc(sent_at) or utc_now()
    return update_email_record(
        session,
        email_id,
        {
            "status": "Sent",
            "gmail_message_id": gmail_message_id.strip(),
            "gmail_thread_id": gmail_thread_id.strip(),
            "sent_at": sent_ts,
            "follow_up_due_at": sent_ts + timedelta(days=max(1, follow_up_after_days)),
        },
    )


def list_follow_up_candidates(
    session: Session,
    *,
    now_utc: datetime | None = None,
    min_interval_days: int = 7,
) -> list[EmailRecord]:
    """Return Sent outbound emails eligible for a follow-up that have no reply and no child follow-up."""
    ref_now = _ensure_utc(now_utc) or utc_now()
    cutoff = ref_now - timedelta(days=max(1, min_interval_days))

    sent_rows = list(
        session.scalars(
            select(EmailRecord).where(
                EmailRecord.direction == "outbound",
                EmailRecord.status.in_(("Sent", "Follow-up Due")),
                EmailRecord.follow_up_eligible.is_(True),
                EmailRecord.reply_received_at.is_(None),
                EmailRecord.sent_at.is_not(None),
            )
        ).all()
    )
    existing_parents = set(
        session.scalars(
            select(EmailRecord.parent_email_id).where(
                EmailRecord.parent_email_id.is_not(None),
                EmailRecord.status != "Cancelled",
            )
        ).all()
    )

    eligible: list[EmailRecord] = []
    for row in sent_rows:
        if row.id in existing_parents:
            continue
        sent_ts = _ensure_utc(row.sent_at)
        if sent_ts is not None and sent_ts <= cutoff:
            eligible.append(row)
    return eligible


def delete_email_record(session: Session, email_id: str) -> bool:
    row = get_email_by_id(session, email_id)
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True
