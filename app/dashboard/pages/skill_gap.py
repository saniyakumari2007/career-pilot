"""Skill Gap Analysis page (live count in M1, demand analytics in M6)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import Skill
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(Skill)) or 0)

    render_milestone_panel(
        title="Skill Gap Analysis",
        milestone="Milestone 6",
        description="Cross-opportunity skill demand analysis and prioritized practical learning recommendations.",
        record_count=count,
        planned_capabilities=[
            "Aggregate frequently requested frameworks, languages, tools, and project patterns.",
            "Compare market demand against your verified skills.",
            "Generate focused skill gap reports and practical project improvement steps.",
        ],
    )
