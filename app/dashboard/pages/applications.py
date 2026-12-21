"""Application Tracker page (live count in M1, preparation assistant in M6)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import APPLICATION_STATUSES, Application
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(Application)) or 0)

    render_milestone_panel(
        title="Application Tracker",
        milestone="Milestone 6",
        description="End-to-end preparation, deadline tracking, duplicate prevention, and confirmation records.",
        record_count=count,
        planned_capabilities=[
            "Track all lifecycle statuses: " + " → ".join(APPLICATION_STATUSES),
            "Prevent duplicate applications with deterministic deduplication keys.",
            "Prepare grounded application answers and link approved resume versions.",
            "Record confirmation details once submitted with your explicit approval.",
        ],
        compliance_note="CAREER PILOT never submits an application or shares personal documents without explicit approval.",
    )
