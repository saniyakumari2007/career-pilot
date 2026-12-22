"""Email Outreach Agent pipeline (Milestone 4).

Coordinates:
  pause check -> grounded draft generation -> duplicate prevention ->
  EmailRecord persistence -> ApprovalRequest queue -> optional Gmail draft save ->
  ActivityLogger audit trail.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.models import EmailRecord
from app.database.repositories.activity_repo import record_approval_request
from app.database.repositories.company_repo import get_company_by_id
from app.database.repositories.email_repo import (
    build_email_dedup_key,
    create_email_record,
    get_email_by_dedup_key,
    get_email_by_id,
    is_valid_email_address,
    update_email_record,
)
from app.database.repositories.opportunity_repo import list_opportunities
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.recruiter_repo import get_recruiter_by_id
from app.logging_system.activity_logger import ActivityLogger
from app.services.email_outreach.email_generator import (
    NvidiaEmailGenerator,
    generate_template_email,
)
from app.services.email_outreach.gmail_client import GmailClient, GmailClientError
from app.services.email_outreach.gmail_oauth import GmailAuthError
from app.services.email_outreach.schemas import EmailCategory, EmailOutreachRunResult
from app.utils.security import redact_secrets


def _profile_to_dict(p: Any) -> dict[str, Any]:
    return {
        "full_name": p.full_name,
        "degree": p.degree,
        "university": p.university,
        "academic_year": p.academic_year,
        "cgpa": p.cgpa,
        "primary_interests": list(p.primary_interests or []),
        "flagship_project": p.flagship_project,
        "leadership_roles": list(p.leadership_roles or []),
        "target_window": p.target_window,
        "preferred_duration": p.preferred_duration,
        "github_url": p.github_url,
    }


class EmailOutreachEngine:
    """Draft-only Email Outreach orchestrator with mandatory human approval."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        generator: NvidiaEmailGenerator | None = None,
        gmail_client: GmailClient | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._generator = generator
        self._gmail_client = gmail_client
        self._logger = activity_logger or ActivityLogger()

    def generate_and_save_draft(
        self,
        session: Session,
        *,
        email_type: EmailCategory,
        company_id: str | None = None,
        recruiter_id: str | None = None,
        opportunity_id: str | None = None,
        explicit_recipient: str = "",
        incoming_context: str = "",
        use_llm: bool = False,
        save_to_gmail: bool = False,
        ignore_pause: bool = False,
    ) -> EmailOutreachRunResult:
        """Generate a personalized draft, persist locally, queue approval, and optionally save to Gmail."""
        result = EmailOutreachRunResult()
        secrets = self._settings.configured_secrets()

        if not ignore_pause and is_system_paused(session):
            result.paused = True
            exec_row = self._logger.log_action(
                session,
                agent_name="email_outreach",
                task_description="Skipped email draft generation: system is paused",
                execution_status="skipped",
            )
            result.execution_id = exec_row.id
            return result

        profile = _profile_to_dict(get_profile(session))
        comp = get_company_by_id(session, company_id) if company_id else None
        rec = get_recruiter_by_id(session, recruiter_id) if recruiter_id else None
        opp = None
        if opportunity_id:
            matches = [o for o in list_opportunities(session, limit=500) if o.id == opportunity_id]
            opp = matches[0] if matches else None

        # Recipient provenance: explicit user input OR verified/published recruiter email (NEVER guessed)
        recipient = ""
        recipient_source = ""
        if explicit_recipient.strip():
            if not is_valid_email_address(explicit_recipient):
                err = f"Invalid recipient email address: {explicit_recipient}"
                result.errors.append(err)
                return result
            recipient = explicit_recipient.strip()
            recipient_source = "user_supplied"
        elif rec is not None and rec.public_email and is_valid_email_address(rec.public_email):
            recipient = rec.public_email.strip()
            recipient_source = "recruiter_public_email"

        dk = build_email_dedup_key(
            email_type=email_type,
            recipient=recipient,
            company_id=comp.id if comp else None,
            opportunity_id=opp.id if opp else None,
            recruiter_id=rec.id if rec else None,
        )
        existing = get_email_by_dedup_key(session, dk)
        if existing is not None and existing.status != "Cancelled":
            result.email_record_id = existing.id
            result.gmail_draft_id = existing.gmail_draft_id
            result.status = existing.status
            result.duplicate_prevented = True
            exec_row = self._logger.log_action(
                session,
                agent_name="email_outreach",
                task_description="Prevented duplicate email draft creation",
                execution_status="skipped",
                output_summary=f"Existing record {existing.id} ({existing.status})",
                related_company_id=comp.id if comp else None,
                related_opportunity_id=opp.id if opp else None,
            )
            result.execution_id = exec_row.id
            return result

        comp_dict = (
            {
                "name": comp.name,
                "ai_ml_activities": comp.ai_ml_activities,
                "research_activities": comp.research_activities,
            }
            if comp
            else None
        )
        rec_dict = {"name": rec.name, "role": rec.role} if rec else None
        opp_dict = (
            {
                "position": opp.position,
                "company_name": opp.company_name,
                "required_skills": list(opp.required_skills or []),
            }
            if opp
            else None
        )

        if use_llm and (self._generator is not None or (self._settings.nvidia_api_key or "").strip()):
            gen = self._generator or NvidiaEmailGenerator(self._settings.nvidia_api_key)
            draft = gen.generate(
                email_type=email_type,
                profile=profile,
                company=comp_dict,
                recruiter=rec_dict,
                opportunity=opp_dict,
                recipient_email=recipient,
                recipient_source=recipient_source,
                incoming_context=incoming_context,
            )
        else:
            draft = generate_template_email(
                email_type=email_type,
                profile=profile,
                company=comp_dict,
                recruiter=rec_dict,
                opportunity=opp_dict,
                recipient_email=recipient,
                recipient_source=recipient_source,
                incoming_context=incoming_context,
            )

        notes = ""
        if draft.missing_fields:
            notes = "Needs verification/input: " + ", ".join(draft.missing_fields)

        record = create_email_record(
            session,
            email_type=email_type,
            recipient=recipient,
            subject=draft.subject,
            body=draft.body,
            company_id=comp.id if comp else None,
            opportunity_id=opp.id if opp else None,
            recruiter_id=rec.id if rec else None,
            status="Draft Generated",
            approval_status="pending",
            recipient_source=recipient_source,
            notes=notes,
            dedup_key=dk,
        )
        result.email_record_id = record.id
        result.status = record.status

        approval = record_approval_request(
            session,
            action_type="email_send",
            agent_name="email_outreach",
            title=f"Approve email draft: {draft.subject[:80]}",
            summary=f"To: {recipient or '[Missing recipient]'} | Category: {email_type}",
            payload_preview={
                "recipient": recipient,
                "subject": draft.subject,
                "body_preview": draft.body[:300],
            },
            target_table="email_records",
            target_id=record.id,
        )
        result.approval_request_id = approval.id

        if save_to_gmail:
            if not recipient:
                result.errors.append("Cannot save to Gmail without a verified or user-supplied recipient email.")
            elif self._gmail_client is None:
                result.errors.append("Gmail client is not connected.")
            else:
                try:
                    g_draft = self._gmail_client.create_draft(
                        recipient=recipient,
                        subject=draft.subject,
                        body=draft.body,
                    )
                    update_email_record(
                        session,
                        record.id,
                        {
                            "gmail_draft_id": g_draft.gmail_draft_id,
                            "gmail_message_id": g_draft.gmail_message_id,
                            "gmail_thread_id": g_draft.gmail_thread_id,
                            "status": "Draft Saved",
                        },
                    )
                    result.gmail_draft_id = g_draft.gmail_draft_id
                    result.status = "Draft Saved"
                except (GmailAuthError, GmailClientError) as exc:
                    safe_err = redact_secrets(str(exc), secrets)
                    result.errors.append(safe_err)
                    self._logger.log_error(
                        session,
                        component="email_outreach.gmail",
                        message=safe_err,
                        exc=exc,
                    )

        exec_row = self._logger.log_action(
            session,
            agent_name="email_outreach",
            task_description=f"Generated email draft ({email_type})",
            execution_status="partial" if result.errors else "success",
            output_summary=f"email_id={record.id} status={result.status} gmail_draft={result.gmail_draft_id or 'none'}",
            error_details=" | ".join(result.errors)[:500],
            related_company_id=comp.id if comp else None,
            related_opportunity_id=opp.id if opp else None,
        )
        result.execution_id = exec_row.id
        return result

    def sync_draft_to_gmail(
        self,
        session: Session,
        email_id: str,
        gmail_client: GmailClient,
    ) -> EmailRecord:
        """Create or update the corresponding Gmail draft for an existing EmailRecord."""
        record = get_email_by_id(session, email_id)
        if record is None:
            raise ValueError(f"EmailRecord not found: {email_id}")
        if not is_valid_email_address(record.recipient):
            raise ValueError("A valid recipient email address is required before saving to Gmail.")

        if record.gmail_draft_id:
            g_draft = gmail_client.update_draft(
                gmail_draft_id=record.gmail_draft_id,
                recipient=record.recipient,
                subject=record.subject,
                body=record.body,
                thread_id=record.gmail_thread_id,
            )
            action_desc = f"Updated Gmail draft {g_draft.gmail_draft_id}"
        else:
            g_draft = gmail_client.create_draft(
                recipient=record.recipient,
                subject=record.subject,
                body=record.body,
                thread_id=record.gmail_thread_id,
            )
            action_desc = f"Saved new Gmail draft {g_draft.gmail_draft_id}"

        updated = update_email_record(
            session,
            record.id,
            {
                "gmail_draft_id": g_draft.gmail_draft_id,
                "gmail_message_id": g_draft.gmail_message_id,
                "gmail_thread_id": g_draft.gmail_thread_id,
                "status": "Draft Saved" if record.status in ("Draft", "Draft Generated") else record.status,
            },
        )
        assert updated is not None
        self._logger.log_action(
            session,
            agent_name="email_outreach",
            task_description=action_desc,
            output_summary=f"email_id={record.id} recipient={record.recipient}",
            related_company_id=record.company_id,
            related_opportunity_id=record.opportunity_id,
        )
        return updated
