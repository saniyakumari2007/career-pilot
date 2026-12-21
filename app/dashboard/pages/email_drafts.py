"""Email Drafts page (live count in M1, Gmail OAuth integration in M4)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import EmailRecord
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(EmailRecord)) or 0)

    render_milestone_panel(
        title="Email Drafts & Outreach",
        milestone="Milestone 4",
        description="Official Gmail API + OAuth draft-only outreach, reply tracking, and approval gate.",
        record_count=count,
        planned_capabilities=[
            "Connect Gmail securely via OAuth 2.0 (zero password storage).",
            "Generate personalized enquiry, application, and follow-up drafts grounded in your real profile and GENESIS project.",
            "Require explicit human approval before any email leaves draft status.",
            "Organize sent emails and detect relevant replies into communication history.",
        ],
        compliance_note="Draft-only by default. Bulk unsolicited emails are disabled by architecture.",
    )
