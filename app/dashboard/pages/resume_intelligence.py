"""Resume Intelligence page (live count in M1, PDF analysis & versioning in M6)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.dashboard.components.ui import render_milestone_panel
from app.database.models import ResumeVersion
from app.database.session import session_scope


def render() -> None:
    with session_scope() as session:
        count = int(session.scalar(select(func.count()).select_from(ResumeVersion)) or 0)

    render_milestone_panel(
        title="Resume Intelligence",
        milestone="Milestone 6",
        description="PDF parsing, ATS readability review, JD comparison, and approval-gated resume versioning.",
        record_count=count,
        planned_capabilities=[
            "Parse uploaded PDF resumes and extract verified skills and projects.",
            "Compare resume content against shortlisted job descriptions.",
            "Suggest concrete, truthful improvements and maintain version history.",
            "Require explicit user approval for every resume modification.",
        ],
        compliance_note="Never invents work experience, certifications, projects, or skills.",
    )
