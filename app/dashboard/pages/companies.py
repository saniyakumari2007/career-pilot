"""Company Intelligence page (live count in M1, research agent in M3)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import Company
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(Company)) or 0)

    render_milestone_panel(
        title="Company Intelligence",
        milestone="Milestone 3",
        description="Permanent company knowledge base preventing redundant research.",
        record_count=count,
        planned_capabilities=[
            "Identify primary products, technology domain, and active AI/ML initiatives.",
            "Store verified official career pages, technical departments, and recruitment signals.",
            "Track freshness windows to skip repeat research unless new announcements appear.",
            "Surface promising organizations likely to open relevant internships.",
        ],
    )
