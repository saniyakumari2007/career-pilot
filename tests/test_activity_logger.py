"""Tests for activity logging, error capture, approval lifecycle, and real-event reports."""

from __future__ import annotations

from datetime import date, datetime, timezone

from app.database.models import (
    Application,
    Company,
    EmailRecord,
    NetworkingHistory,
    Opportunity,
    Recruiter,
)
from app.database.repositories.activity_repo import (
    decide_approval_request,
    list_agent_executions,
    list_approval_requests,
    list_daily_logs,
    list_errors,
    record_approval_request,
)
from app.database.session import dispose_engines, session_scope
from app.logging_system.activity_logger import ActivityLogger
from app.utils.security import compute_dedup_key


def test_activity_and_error_logs_redact_secrets(temp_db_url: str) -> None:
    logger = ActivityLogger()
    with session_scope(temp_db_url) as session:
        exec_row = logger.log_action(
            session,
            agent_name="internship_discovery",
            task_description="Test query with key nvapi-1234567890ABCDEF",
            output_summary="Done",
        )
        logger.log_error(
            session,
            component="test_component",
            message="Failed token gsk_9876543210XYZ",
            exc=RuntimeError("boom"),
            execution_id=exec_row.id,
        )

    with session_scope(temp_db_url) as session:
        execs = list_agent_executions(session)
        errs = list_errors(session)
        assert len(execs) == 1
        assert "nvapi-1234567890ABCDEF" not in execs[0].task_description
        assert "[REDACTED]" in execs[0].task_description
        assert len(errs) == 1
        assert "gsk_9876543210XYZ" not in errs[0].message
        assert errs[0].error_type == "RuntimeError"


def test_daily_weekly_monthly_reports_use_real_events_and_persist(temp_db_url: str) -> None:
    target_day = date(2026, 12, 21)
    sample_ts = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)
    logger = ActivityLogger(tz_name="Asia/Kolkata")

    with session_scope(temp_db_url) as session:
        cmp = Company(
            dedup_key=compute_dedup_key("Research Lab"),
            name="Research Lab",
            created_at=sample_ts,
        )
        session.add(cmp)
        session.flush()
        session.add_all(
            [
                Opportunity(
                    dedup_key=compute_dedup_key("Research Lab", "AI Intern", "https://lab.example/1"),
                    company_id=cmp.id,
                    company_name="Research Lab",
                    position="AI Intern",
                    relevance_score=82.0,
                    discovered_at=sample_ts,
                ),
                Opportunity(
                    dedup_key=compute_dedup_key("Research Lab", "QA Intern", "https://lab.example/2"),
                    company_id=cmp.id,
                    company_name="Research Lab",
                    position="QA Intern",
                    relevance_score=30.0,
                    discovered_at=sample_ts,
                ),
                Recruiter(
                    dedup_key=compute_dedup_key("Recruiter A", "https://linkedin.com/in/a"),
                    company_id=cmp.id,
                    name="Recruiter A",
                    discovered_at=sample_ts,
                ),
                EmailRecord(
                    dedup_key=compute_dedup_key("eml1"),
                    company_id=cmp.id,
                    direction="outbound",
                    status="Draft",
                    subject="Summer 2027 AI Internship",
                    created_at=sample_ts,
                ),
                NetworkingHistory(
                    draft_content="Hello!",
                    status="Draft",
                    created_at=sample_ts,
                ),
                Application(
                    dedup_key=compute_dedup_key("app1"),
                    company_id=cmp.id,
                    company_name="Research Lab",
                    position="AI Intern",
                    status="Submitted",
                    submitted_at=sample_ts,
                ),
            ]
        )
        record_approval_request(
            session,
            action_type="email_send",
            agent_name="email_outreach",
            title="Send enquiry email",
        )
        daily = logger.generate_daily_report(session, target_date=target_day)
        weekly = logger.generate_weekly_report(session, anchor_date=target_day)
        monthly = logger.generate_monthly_report(session, year=2026, month=12)

        assert daily.internships_discovered == 2
        assert daily.relevant_opportunities == 1
        assert daily.companies_researched == 1
        assert daily.recruiters_identified == 1
        assert daily.email_drafts_created == 1
        assert daily.linkedin_messages_prepared == 1
        assert daily.applications_submitted == 1
        assert daily.pending_approvals == 1
        assert "CAREER PILOT — DAILY REPORT" in daily.report_markdown
        assert "Date: 21 December 2026" in daily.report_markdown
        assert weekly.metrics["internships_discovered"] == 2
        assert monthly.report_month == "2026-12"

    # Verify reports survive simulated restart
    dispose_engines()
    with session_scope(temp_db_url) as session:
        persisted = list_daily_logs(session)
        assert len(persisted) == 1
        assert persisted[0].report_date == target_day

        # Re-generating for the same day must upsert cleanly (no duplicate rows)
        logger.generate_daily_report(session, target_date=target_day)
        assert len(list_daily_logs(session)) == 1


def test_approval_request_lifecycle(temp_db_url: str) -> None:
    with session_scope(temp_db_url) as session:
        req = record_approval_request(
            session,
            action_type="application_submit",
            agent_name="application_assistant",
            title="Submit application to Example Corp",
            payload_preview={"company": "Example Corp"},
        )
        req_id = req.id

    with session_scope(temp_db_url) as session:
        pending = list_approval_requests(session, status="pending")
        assert len(pending) == 1
        decided = decide_approval_request(session, req_id, "approved", note="Looks accurate")
        assert decided is not None
        assert decided.status == "approved"
        assert decided.decided_at is not None
        assert list_approval_requests(session, status="pending") == []
