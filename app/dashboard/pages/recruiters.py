"""Recruiter Database page (live count in M1, research module in M3)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import Recruiter
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(Recruiter)) or 0)

    render_milestone_panel(
        title="Recruiter Database",
        milestone="Milestone 3",
        description="Publicly available recruiters, hiring managers, researchers, and relevant university alumni.",
        record_count=count,
        planned_capabilities=[
            "Catalog public profiles with role, company, URL, relevance note, and contact status.",
            "Link contacts directly to target companies and shortlisted opportunities.",
            "Maintain complete interaction history across email and networking.",
        ],
        compliance_note="Zero private-data scraping, access bypasses, or CAPTCHA automation.",
    )
