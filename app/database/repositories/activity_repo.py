"""Repositories for agent execution logs, errors, reports, approvals, and system flags."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    AgentExecution,
    ApprovalRequest,
    DailyActivityLog,
    ErrorLog,
    MonthlyReport,
    SystemState,
    WeeklyReport,
)


def get_system_flag(session: Session, key: str, default: str = "") -> str:
    row = session.get(SystemState, key)
    return row.value if row is not None else default


def set_system_flag(session: Session, key: str, value: str) -> SystemState:
    row = session.get(SystemState, key)
    if row is None:
        row = SystemState(key=key, value=value)
        session.add(row)
    else:
        row.value = value
    session.flush()
    return row


def list_agent_executions(
    session: Session,
    limit: int = 100,
    offset: int = 0,
    agent_name: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[AgentExecution]:
    stmt = select(AgentExecution)
    if agent_name and agent_name != "All":
        stmt = stmt.where(AgentExecution.agent_name == agent_name)
    if status and status != "All":
        stmt = stmt.where(AgentExecution.execution_status == status)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            AgentExecution.task_description.ilike(pattern)
            | AgentExecution.output_summary.ilike(pattern)
            | AgentExecution.error_details.ilike(pattern)
        )
    stmt = stmt.order_by(desc(AgentExecution.timestamp)).limit(limit).offset(offset)
    return list(session.scalars(stmt).all())


def list_distinct_agents(session: Session) -> list[str]:
    stmt = select(AgentExecution.agent_name).distinct().order_by(AgentExecution.agent_name)
    return list(session.scalars(stmt).all())


def list_errors(
    session: Session,
    limit: int = 50,
    include_resolved: bool = True,
) -> list[ErrorLog]:
    stmt = select(ErrorLog)
    if not include_resolved:
        stmt = stmt.where(ErrorLog.resolved.is_(False))
    stmt = stmt.order_by(desc(ErrorLog.timestamp)).limit(limit)
    return list(session.scalars(stmt).all())


def list_approval_requests(
    session: Session,
    status: str | None = None,
    limit: int = 50,
) -> list[ApprovalRequest]:
    stmt = select(ApprovalRequest)
    if status and status != "All":
        stmt = stmt.where(ApprovalRequest.status == status)
    stmt = stmt.order_by(desc(ApprovalRequest.created_at)).limit(limit)
    return list(session.scalars(stmt).all())


def decide_approval_request(
    session: Session,
    request_id: str,
    decision: str,
    note: str = "",
) -> ApprovalRequest | None:
    if decision not in {"approved", "rejected"}:
        raise ValueError(f"Invalid approval decision: {decision}")
    row = session.get(ApprovalRequest, request_id)
    if row is None:
        return None
    row.status = decision
    row.decision_note = note
    row.decided_at = utc_now()
    session.flush()
    return row


def upsert_daily_log(
    session: Session,
    report_date: date,
    metrics: dict[str, int],
    report_markdown: str,
) -> DailyActivityLog:
    row = session.scalar(
        select(DailyActivityLog).where(DailyActivityLog.report_date == report_date)
    )
    if row is None:
        row = DailyActivityLog(report_date=report_date)
        session.add(row)
    row.internships_discovered = metrics["internships_discovered"]
    row.relevant_opportunities = metrics["relevant_opportunities"]
    row.companies_researched = metrics["companies_researched"]
    row.recruiters_identified = metrics["recruiters_identified"]
    row.email_drafts_created = metrics["email_drafts_created"]
    row.linkedin_messages_prepared = metrics["linkedin_messages_prepared"]
    row.applications_submitted = metrics["applications_submitted"]
    row.errors_count = metrics["errors_count"]
    row.pending_approvals = metrics["pending_approvals"]
    row.agent_executions_count = metrics["agent_executions_count"]
    row.report_markdown = report_markdown
    session.flush()
    return row


def list_daily_logs(session: Session, limit: int = 30) -> list[DailyActivityLog]:
    stmt = (
        select(DailyActivityLog)
        .order_by(desc(DailyActivityLog.report_date))
        .limit(limit)
    )
    return list(session.scalars(stmt).all())


def upsert_weekly_report(
    session: Session,
    week_start: date,
    week_end: date,
    metrics: dict[str, int],
    highlights: list[str],
    report_markdown: str,
) -> WeeklyReport:
    row = session.scalar(
        select(WeeklyReport).where(
            WeeklyReport.week_start == week_start,
            WeeklyReport.week_end == week_end,
        )
    )
    if row is None:
        row = WeeklyReport(week_start=week_start, week_end=week_end)
        session.add(row)
    row.metrics = metrics
    row.highlights = highlights
    row.report_markdown = report_markdown
    session.flush()
    return row


def list_weekly_reports(session: Session, limit: int = 20) -> list[WeeklyReport]:
    stmt = select(WeeklyReport).order_by(desc(WeeklyReport.week_start)).limit(limit)
    return list(session.scalars(stmt).all())


def upsert_monthly_report(
    session: Session,
    report_month: str,
    metrics: dict[str, int],
    verified_findings: list[str],
    predictions: list[str],
    report_markdown: str,
) -> MonthlyReport:
    row = session.scalar(
        select(MonthlyReport).where(MonthlyReport.report_month == report_month)
    )
    if row is None:
        row = MonthlyReport(report_month=report_month)
        session.add(row)
    row.metrics = metrics
    row.verified_findings = verified_findings
    row.predictions = predictions
    row.report_markdown = report_markdown
    session.flush()
    return row


def list_monthly_reports(session: Session, limit: int = 12) -> list[MonthlyReport]:
    stmt = select(MonthlyReport).order_by(desc(MonthlyReport.report_month)).limit(limit)
    return list(session.scalars(stmt).all())


def create_agent_execution(
    session: Session,
    *,
    agent_name: str,
    task_description: str,
    execution_status: str = "success",
    input_reference: str = "",
    output_summary: str = "",
    error_details: str = "",
    duration_ms: int | None = None,
    related_company_id: str | None = None,
    related_opportunity_id: str | None = None,
    timestamp: datetime | None = None,
) -> AgentExecution:
    entry = AgentExecution(
        agent_name=agent_name,
        task_description=task_description,
        execution_status=execution_status,
        input_reference=input_reference,
        output_summary=output_summary,
        error_details=error_details,
        duration_ms=duration_ms,
        related_company_id=related_company_id,
        related_opportunity_id=related_opportunity_id,
        timestamp=timestamp or utc_now(),
    )
    session.add(entry)
    session.flush()
    return entry


def create_error_log(
    session: Session,
    *,
    component: str,
    message: str,
    severity: str = "ERROR",
    error_type: str = "",
    traceback_excerpt: str = "",
    execution_id: str | None = None,
    timestamp: datetime | None = None,
) -> ErrorLog:
    err = ErrorLog(
        component=component,
        message=message,
        severity=severity,
        error_type=error_type,
        traceback_excerpt=traceback_excerpt,
        execution_id=execution_id,
        timestamp=timestamp or utc_now(),
    )
    session.add(err)
    session.flush()
    return err


def record_approval_request(
    session: Session,
    *,
    action_type: str,
    agent_name: str,
    title: str,
    summary: str = "",
    payload_preview: dict[str, Any] | None = None,
    target_table: str = "",
    target_id: str = "",
) -> ApprovalRequest:
    req = ApprovalRequest(
        action_type=action_type,
        agent_name=agent_name,
        title=title,
        summary=summary,
        payload_preview=payload_preview or {},
        target_table=target_table,
        target_id=target_id,
        status="pending",
    )
    session.add(req)
    session.flush()
    return req
