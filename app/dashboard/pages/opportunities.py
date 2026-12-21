"""Internship Opportunities page (live count in M1, discovery engine in M2)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import Opportunity
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(Opportunity)) or 0)

    render_milestone_panel(
        title="Internship Opportunities",
        milestone="Milestone 2",
        description="Verified discovery, eligibility checking, weighted relevance scoring, and deduplicated tracking.",
        record_count=count,
        planned_capabilities=[
            "Search official company career pages, verified portals, government programmes, IIT/IIIT/NIT & research labs.",
            "Extract JD, eligibility requirements, deadline, duration, stipend, location, and work mode.",
            "Weighted scoring across technical fit, eligibility, May–June 2027 2-month window, location priority, stipend, and deadline.",
            "Deterministic deduplication using canonical URL + company/position hash.",
        ],
        compliance_note="Opportunities and links are never fabricated. Uncertain eligibility stays labeled 'needs_verification'.",
    )
