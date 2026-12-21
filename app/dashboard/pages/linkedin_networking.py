"""LinkedIn Networking page (live count in M1, preparation assistant in M5)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import NetworkingHistory
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(NetworkingHistory)) or 0)

    render_milestone_panel(
        title="LinkedIn Networking",
        milestone="Milestone 5",
        description="Personalized connection request drafts, follow-up notes, and manual outreach tracking.",
        record_count=count,
        planned_capabilities=[
            "Draft tailored connection notes referencing public role details and relevant GENESIS work.",
            "Prepare structured follow-up drafts tied to opportunity status.",
            "Track approval decisions and interaction history per recruiter or alumnus.",
        ],
        compliance_note="No scraping, no automated bulk messaging, and no ToS violations. All messages require explicit approval.",
    )
