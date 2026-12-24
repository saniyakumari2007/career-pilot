"""Repository for persistent Application records, deduplication, and status history."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    APPLICATION_STATUSES,
    Application,
    ApplicationStatusHistory,
    Company,
    Opportunity,
)
from app.utils.security import compute_dedup_key

ALLOWED_STATUS_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "Saved": ("Researching", "Preparing", "Ready for Review", "Withdrawn", "Expired"),
    "Discovered": ("Saved", "Researching", "Preparing", "Under Review", "Shortlisted", "Withdrawn", "Expired"),
    "Researching": ("Preparing", "Ready for Review", "Shortlisted", "Withdrawn", "Expired"),
    "Under Review": ("Researching", "Preparing", "Shortlisted", "Withdrawn", "Expired"),
    "Shortlisted": ("Preparing", "Ready for Review", "Ready to Apply", "Withdrawn", "Expired"),
    "Preparing": ("Ready for Review", "Ready to Apply", "Withdrawn", "Expired"),
    "Ready for Review": ("Preparing", "Ready to Apply", "Submitted", "Withdrawn", "Expired"),
    "Ready to Apply": ("Ready for Review", "Submitted", "Withdrawn", "Expired"),
    "Submitted": ("Assessment", "Interview", "Offer", "Selected", "Rejected", "Withdrawn"),
    "Assessment": ("Interview", "Offer", "Selected", "Rejected", "Withdrawn"),
    "Interview": ("Offer", "Selected", "Rejected", "Withdrawn"),
    "Offer": ("Selected", "Withdrawn"),
    "Selected": ("Withdrawn",),
    "Rejected": (),
    "Withdrawn": ("Saved",),
    "Expired": ("Saved", "Preparing"),
}

EDITABLE_APPLICATION_FIELDS: frozenset[str] = frozenset(
    {
        "resume_version_id",
        "official_form_url",
        "source_url",
        "deadline",
        "prepared_answers",
        "attached_documents",
        "confirmation_details",
        "notes",
        "approval_status",
        "eligibility_status",
        "eligibility_details",
        "resume_match_score",
        "resume_match_details",
        "cover_letter_draft",
        "preparation_package",
        "documents_checklist",
        "reminder_sent_offsets",
    }
)


def build_application_dedup_key(
    *,
    opportunity_id: str | None = None,
    company_name: str = "",
    position: str = "",
    official_form_url: str = "",
) -> str:
    """Build deterministic deduplication key preventing duplicate applications for the same opportunity."""
    if opportunity_id and opportunity_id.strip():
        return compute_dedup_key("app_opp", opportunity_id.strip())
    return compute_dedup_key(
        "app_manual",
        company_name.strip().lower(),
        position.strip().lower(),
        official_form_url.strip().lower(),
    )


def is_valid_status_transition(current_status: str, new_status: str) -> bool:
    """Return True if transitioning from current_status to new_status is valid."""
    if new_status not in APPLICATION_STATUSES:
        return False
    if current_status == new_status:
        return True
    allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, ())
    return new_status in allowed


def _record_status_history(
    session: Session,
    *,
    application_id: str,
    from_status: str,
    to_status: str,
    changed_by: str = "system",
    reason: str = "",
    changed_at: datetime | None = None,
) -> ApplicationStatusHistory:
    entry = ApplicationStatusHistory(
        application_id=application_id,
        from_status=from_status,
        to_status=to_status,
        changed_by=changed_by,
        reason=reason,
        changed_at=changed_at or utc_now(),
    )
    session.add(entry)
    session.flush()
    return entry


def create_application_from_opportunity(
    session: Session,
    opportunity: Opportunity,
    *,
    initial_status: str = "Saved",
    notes: str = "",
    is_mock: bool = False,
) -> tuple[Application, bool]:
    """Create a persistent Application linked to an Opportunity, or return existing if deduplicated."""
    if initial_status not in APPLICATION_STATUSES:
        raise ValueError(f"Unsupported status '{initial_status}'.")

    key = build_application_dedup_key(opportunity_id=opportunity.id)
    existing = get_application_by_dedup_key(session, key)
    if existing is not None:
        return existing, False

    if opportunity.company_id and session.get(Company, opportunity.company_id) is None:
        raise ValueError(f"Company '{opportunity.company_id}' does not exist.")

    app_row = Application(
        dedup_key=key,
        opportunity_id=opportunity.id,
        company_id=opportunity.company_id,
        company_name=opportunity.company_name,
        position=opportunity.position,
        status=initial_status,
        official_form_url=opportunity.official_apply_url or opportunity.source_url,
        source_url=opportunity.source_url,
        source_type="opportunity_discovery",
        deadline=opportunity.deadline,
        approval_status="pending",
        notes=notes,
        is_mock=is_mock,
    )
    session.add(app_row)
    session.flush()
    _record_status_history(
        session,
        application_id=app_row.id,
        from_status="",
        to_status=initial_status,
        changed_by="system",
        reason=f"Application created from opportunity {opportunity.id}.",
    )
    return app_row, True


def create_manual_application(
    session: Session,
    *,
    company_name: str,
    position: str,
    official_form_url: str = "",
    source_url: str = "",
    deadline: date | None = None,
    company_id: str | None = None,
    initial_status: str = "Saved",
    notes: str = "",
    is_mock: bool = False,
) -> tuple[Application, bool]:
    """Create a manual Application record when an opportunity is not yet in the database."""
    if not company_name.strip() or not position.strip():
        raise ValueError("company_name and position are required for manual applications.")
    if initial_status not in APPLICATION_STATUSES:
        raise ValueError(f"Unsupported status '{initial_status}'.")
    if initial_status == "Submitted":
        raise ValueError("Cannot create an application directly as Submitted without explicit confirmation.")

    key = build_application_dedup_key(
        company_name=company_name,
        position=position,
        official_form_url=official_form_url,
    )
    existing = get_application_by_dedup_key(session, key)
    if existing is not None:
        return existing, False

    if company_id and session.get(Company, company_id) is None:
        raise ValueError(f"Company '{company_id}' does not exist.")

    app_row = Application(
        dedup_key=key,
        company_id=company_id,
        company_name=company_name.strip(),
        position=position.strip(),
        status=initial_status,
        official_form_url=official_form_url.strip(),
        source_url=(source_url or official_form_url).strip(),
        source_type="manual",
        deadline=deadline,
        approval_status="pending",
        notes=notes,
        is_mock=is_mock,
    )
    session.add(app_row)
    session.flush()
    _record_status_history(
        session,
        application_id=app_row.id,
        from_status="",
        to_status=initial_status,
        changed_by="user",
        reason="Manual application record created.",
    )
    return app_row, True


def get_application_by_id(session: Session, application_id: str) -> Application | None:
    return session.get(Application, application_id)


def get_application_by_dedup_key(session: Session, dedup_key: str) -> Application | None:
    return session.scalar(select(Application).where(Application.dedup_key == dedup_key))


def list_applications(
    session: Session,
    *,
    status: str | None = None,
    eligibility_status: str | None = None,
    search_query: str | None = None,
    limit: int = 200,
) -> list[Application]:
    """List applications ordered by most recently updated."""
    stmt = select(Application).order_by(desc(Application.updated_at))
    if status:
        stmt = stmt.where(Application.status == status)
    if eligibility_status:
        stmt = stmt.where(Application.eligibility_status == eligibility_status)
    if search_query and search_query.strip():
        pattern = f"%{search_query.strip()}%"
        stmt = stmt.where(
            or_(
                Application.company_name.ilike(pattern),
                Application.position.ilike(pattern),
                Application.notes.ilike(pattern),
            )
        )
    stmt = stmt.limit(max(1, min(limit, 500)))
    return list(session.scalars(stmt).all())


def list_status_history(session: Session, application_id: str) -> list[ApplicationStatusHistory]:
    """Return chronological status history for an application."""
    stmt = (
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id == application_id)
        .order_by(ApplicationStatusHistory.changed_at.asc())
    )
    return list(session.scalars(stmt).all())


def transition_application_status(
    session: Session,
    application_id: str,
    new_status: str,
    *,
    changed_by: str = "user",
    reason: str = "",
    user_confirmed_submission: bool = False,
    confirmation_details: str = "",
    submitted_at: datetime | None = None,
) -> Application:
    """Validate and apply an application status transition with immutable history logging."""
    app_row = get_application_by_id(session, application_id)
    if app_row is None:
        raise ValueError(f"Application '{application_id}' not found.")

    if not is_valid_status_transition(app_row.status, new_status):
        raise ValueError(
            f"Invalid status transition from '{app_row.status}' to '{new_status}'."
        )

    if new_status == "Submitted":
        if not user_confirmed_submission:
            raise PermissionError(
                "Cannot mark application as Submitted without explicit user confirmation."
            )
        if app_row.approval_status != "approved":
            raise PermissionError(
                "Cannot mark application as Submitted before approval_status is 'approved'."
            )
        now = submitted_at or utc_now()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        app_row.submitted_at = now
        if confirmation_details:
            app_row.confirmation_details = confirmation_details

    prev = app_row.status
    if prev != new_status:
        app_row.status = new_status
        _record_status_history(
            session,
            application_id=app_row.id,
            from_status=prev,
            to_status=new_status,
            changed_by=changed_by,
            reason=reason or f"Status updated to {new_status}.",
        )
    session.flush()
    return app_row


def approve_application_for_submission(
    session: Session,
    application_id: str,
    *,
    notes: str = "",
) -> Application:
    """Explicitly approve an application package for manual submission by the user."""
    app_row = get_application_by_id(session, application_id)
    if app_row is None:
        raise ValueError(f"Application '{application_id}' not found.")
    app_row.approval_status = "approved"
    if notes:
        app_row.notes = f"{app_row.notes}\n{notes}".strip() if app_row.notes else notes
    session.flush()
    return app_row


def update_application_fields(
    session: Session,
    application_id: str,
    **updates: Any,
) -> Application:
    """Update whitelisted fields on an Application while protecting submitted confirmation data."""
    app_row = get_application_by_id(session, application_id)
    if app_row is None:
        raise ValueError(f"Application '{application_id}' not found.")

    if "status" in updates or "submitted_at" in updates:
        raise ValueError("Use transition_application_status() to change status or submitted_at.")

    for field_name, value in updates.items():
        if field_name in EDITABLE_APPLICATION_FIELDS:
            setattr(app_row, field_name, value)
    session.flush()
    return app_row


def delete_application(session: Session, application_id: str) -> bool:
    app_row = get_application_by_id(session, application_id)
    if app_row is None:
        return False
    session.delete(app_row)
    session.flush()
    return True
