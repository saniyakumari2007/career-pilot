"""Aggregated read-only queries powering the Overview Dashboard KPIs."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    AgentExecution,
    Application,
    ApprovalRequest,
    Company,
    EmailRecord,
    ErrorLog,
    NetworkingHistory,
    Opportunity,
    Recruiter,
    ResumeVersion,
    Skill,
    Task,
)
from app.database.repositories.activity_repo import get_system_flag


def get_dashboard_metrics(session: Session, relevance_threshold: float = 60.0) -> dict[str, int | bool]:
    """Return real-time KPI counts computed exclusively from database records."""

    def _count(model: type, *criteria: object) -> int:
        stmt = select(func.count()).select_from(model)
        if criteria:
            stmt = stmt.where(*criteria)
        return int(session.scalar(stmt) or 0)

    return {
        "total_opportunities": _count(Opportunity),
        "relevant_opportunities": _count(
            Opportunity, Opportunity.relevance_score >= relevance_threshold
        ),
        "companies_researched": _count(Company),
        "recruiters_researched": _count(Recruiter),
        "email_drafts": _count(
            EmailRecord,
            EmailRecord.status.in_(("Draft", "Draft Generated", "Draft Saved")),
        ),
        "linkedin_drafts": _count(
            NetworkingHistory,
            NetworkingHistory.status.in_(("Draft", "Message Generated", "Ready for Review")),
        ),
        "applications_total": _count(Application),
        "applications_submitted": _count(
            Application,
            Application.status.in_(("Submitted", "Assessment", "Interview", "Offer", "Selected")),
        ),
        "interviews_received": _count(
            Application, Application.status.in_(("Interview", "Offer", "Selected"))
        ),
        "pending_approvals": _count(
            ApprovalRequest, ApprovalRequest.status == "pending"
        ),
        "resume_versions": _count(ResumeVersion),
        "skills_tracked": _count(Skill),
        "tasks_pending": _count(Task, Task.status == "pending"),
        "agent_executions": _count(AgentExecution),
        "errors_unresolved": _count(ErrorLog, ErrorLog.resolved.is_(False)),
        "system_paused": get_system_flag(session, "system_paused", "false").lower() == "true",
    }
