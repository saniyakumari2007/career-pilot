"""Persistent activity logger and real-event report computation engine."""

from __future__ import annotations

import calendar
import traceback
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.database.models import (
    AgentExecution,
    Application,
    ApprovalRequest,
    Company,
    DailyActivityLog,
    EmailRecord,
    ErrorLog,
    MonthlyReport,
    NetworkingHistory,
    Opportunity,
    Recruiter,
    WeeklyReport,
)
from app.database.repositories.activity_repo import (
    create_agent_execution,
    create_error_log,
    upsert_daily_log,
    upsert_monthly_report,
    upsert_weekly_report,
)
from app.logging_system.app_logger import get_app_logger
from app.logging_system.report_formatter import (
    format_daily_report,
    format_monthly_report,
    format_weekly_report,
)
from app.utils.security import redact_secrets

_RELEVANT_SCORE_THRESHOLD = 60.0


def _local_tz(tz_name: str | None = None) -> ZoneInfo:
    name = tz_name or get_settings().app_timezone
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


def _date_bounds_utc(start_date: date, end_date: date, tz_name: str | None = None) -> tuple[datetime, datetime]:
    """Convert inclusive local calendar dates into [start_utc, end_utc) datetimes."""
    tz = _local_tz(tz_name)
    start_local = datetime.combine(start_date, time.min, tzinfo=tz)
    end_local = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def compute_period_metrics(
    session: Session,
    start_date: date,
    end_date: date,
    *,
    tz_name: str | None = None,
    relevance_threshold: float = _RELEVANT_SCORE_THRESHOLD,
) -> dict[str, int]:
    """Compute strictly factual activity figures from persisted DB records for a date range."""
    start_utc, end_utc = _date_bounds_utc(start_date, end_date, tz_name=tz_name)

    def _range_count(model: type, ts_col: object, *extra: object) -> int:
        stmt = select(func.count()).select_from(model).where(ts_col >= start_utc, ts_col < end_utc)
        if extra:
            stmt = stmt.where(*extra)
        return int(session.scalar(stmt) or 0)

    pending_approvals = int(
        session.scalar(
            select(func.count())
            .select_from(ApprovalRequest)
            .where(ApprovalRequest.status == "pending")
        )
        or 0
    )

    return {
        "internships_discovered": _range_count(Opportunity, Opportunity.discovered_at),
        "relevant_opportunities": _range_count(
            Opportunity,
            Opportunity.discovered_at,
            Opportunity.relevance_score >= relevance_threshold,
        ),
        "companies_researched": _range_count(Company, Company.created_at),
        "recruiters_identified": _range_count(Recruiter, Recruiter.discovered_at),
        "email_drafts_created": _range_count(
            EmailRecord, EmailRecord.created_at, EmailRecord.direction == "outbound"
        ),
        "linkedin_messages_prepared": _range_count(
            NetworkingHistory, NetworkingHistory.created_at
        ),
        "applications_submitted": _range_count(
            Application, Application.submitted_at, Application.submitted_at.is_not(None)
        ),
        "agent_executions_count": _range_count(AgentExecution, AgentExecution.timestamp),
        "errors_count": _range_count(ErrorLog, ErrorLog.timestamp),
        "pending_approvals": pending_approvals,
    }


class ActivityLogger:
    """High-level audit logger writing both to SQLite/Postgres and rotating log files."""

    def __init__(self, tz_name: str | None = None) -> None:
        self._settings = get_settings()
        self._tz_name = tz_name or self._settings.app_timezone
        self._logger = get_app_logger("career_pilot.activity")

    def log_action(
        self,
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
    ) -> AgentExecution:
        secrets = self._settings.configured_secrets()
        safe_task = redact_secrets(task_description, secrets)
        safe_input = redact_secrets(input_reference, secrets)
        safe_output = redact_secrets(output_summary, secrets)
        safe_error = redact_secrets(error_details, secrets)

        entry = create_agent_execution(
            session,
            agent_name=agent_name,
            task_description=safe_task,
            execution_status=execution_status,
            input_reference=safe_input,
            output_summary=safe_output,
            error_details=safe_error,
            duration_ms=duration_ms,
            related_company_id=related_company_id,
            related_opportunity_id=related_opportunity_id,
        )
        self._logger.info(
            "exec_id=%s agent=%s status=%s task=%s",
            entry.id,
            agent_name,
            execution_status,
            safe_task,
        )
        return entry

    def log_error(
        self,
        session: Session,
        *,
        component: str,
        message: str,
        severity: str = "ERROR",
        error_type: str = "",
        exc: BaseException | None = None,
        execution_id: str | None = None,
    ) -> ErrorLog:
        secrets = self._settings.configured_secrets()
        safe_msg = redact_secrets(message, secrets)
        tb_text = ""
        if exc is not None:
            error_type = error_type or type(exc).__name__
            tb_text = redact_secrets(
                "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-2500:],
                secrets,
            )
        err = create_error_log(
            session,
            component=component,
            message=safe_msg,
            severity=severity,
            error_type=error_type,
            traceback_excerpt=tb_text,
            execution_id=execution_id,
        )
        self._logger.error(
            "err_id=%s component=%s type=%s msg=%s",
            err.id,
            component,
            error_type,
            safe_msg,
        )
        return err

    def today_local(self) -> date:
        return datetime.now(_local_tz(self._tz_name)).date()

    def generate_daily_report(
        self,
        session: Session,
        target_date: date | None = None,
    ) -> DailyActivityLog:
        day = target_date or self.today_local()
        metrics = compute_period_metrics(session, day, day, tz_name=self._tz_name)
        markdown = format_daily_report(day, metrics)
        return upsert_daily_log(session, day, metrics, markdown)

    def generate_weekly_report(
        self,
        session: Session,
        anchor_date: date | None = None,
    ) -> WeeklyReport:
        day = anchor_date or self.today_local()
        week_start = day - timedelta(days=day.weekday())
        week_end = week_start + timedelta(days=6)
        metrics = compute_period_metrics(session, week_start, week_end, tz_name=self._tz_name)

        highlights: list[str] = []
        if metrics["internships_discovered"]:
            highlights.append(
                f"Discovered {metrics['internships_discovered']} internship listing(s) ({metrics['relevant_opportunities']} relevant)."
            )
        if metrics["companies_researched"]:
            highlights.append(f"Researched {metrics['companies_researched']} company profile(s).")
        if metrics["applications_submitted"]:
            highlights.append(f"Submitted {metrics['applications_submitted']} approved application(s).")
        if metrics["errors_count"]:
            highlights.append(f"Recorded {metrics['errors_count']} error(s) requiring review.")

        markdown = format_weekly_report(week_start, week_end, metrics, highlights)
        return upsert_weekly_report(session, week_start, week_end, metrics, highlights, markdown)

    def generate_monthly_report(
        self,
        session: Session,
        year: int | None = None,
        month: int | None = None,
        verified_findings: list[str] | None = None,
        predictions: list[str] | None = None,
    ) -> MonthlyReport:
        today = self.today_local()
        y = year or today.year
        m = month or today.month
        last_day = calendar.monthrange(y, m)[1]
        start_d = date(y, m, 1)
        end_d = date(y, m, last_day)
        report_month = f"{y:04d}-{m:02d}"

        metrics = compute_period_metrics(session, start_d, end_d, tz_name=self._tz_name)
        verified = verified_findings or []
        preds = predictions or []
        markdown = format_monthly_report(report_month, metrics, verified, preds)
        return upsert_monthly_report(session, report_month, metrics, verified, preds, markdown)
