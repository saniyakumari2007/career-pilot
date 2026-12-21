"""Tests for database schema, constraints, deduplication, and restart persistence."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.database.models import Company, Opportunity
from app.database.repositories.activity_repo import get_system_flag, set_system_flag
from app.database.repositories.overview_repo import get_dashboard_metrics
from app.database.repositories.profile_repo import get_profile, update_profile
from app.database.session import create_db_engine, dispose_engines, session_scope
from app.utils.security import compute_dedup_key

EXPECTED_TABLES = {
    "user_profiles",
    "companies",
    "opportunities",
    "recruiters",
    "networking_history",
    "applications",
    "email_records",
    "resume_versions",
    "skills",
    "tasks",
    "agent_executions",
    "error_logs",
    "daily_activity_logs",
    "weekly_reports",
    "monthly_reports",
    "approval_requests",
    "system_state",
}


def test_all_required_tables_created(temp_db_url: str) -> None:
    engine = create_db_engine(temp_db_url)
    tables = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables)


def test_profile_and_pause_flag_persist_across_restart(temp_db_url: str) -> None:
    with session_scope(temp_db_url) as session:
        profile = get_profile(session)
        assert profile.university == "VIT-AP University"
        update_profile(session, {"cgpa": 9.25, "email": "student@vitap.example"})
        set_system_flag(session, "system_paused", "true")

    # Simulate process restart by disposing all cached engines & sessions.
    dispose_engines()

    with session_scope(temp_db_url) as session:
        reloaded = get_profile(session)
        assert reloaded.cgpa == 9.25
        assert reloaded.email == "student@vitap.example"
        assert get_system_flag(session, "system_paused") == "true"


def test_duplicate_opportunity_rejected_by_unique_dedup_key(temp_db_url: str) -> None:
    key = compute_dedup_key("Acme AI", "GenAI Intern", "https://acme.example/apply")
    with session_scope(temp_db_url) as session:
        session.add(
            Opportunity(
                dedup_key=key,
                company_name="Acme AI",
                position="GenAI Intern",
                official_apply_url="https://acme.example/apply",
            )
        )

    with pytest.raises(IntegrityError):
        with session_scope(temp_db_url) as session:
            session.add(
                Opportunity(
                    dedup_key=key,
                    company_name="Acme AI",
                    position="GenAI Intern",
                    official_apply_url="https://acme.example/apply",
                )
            )


def test_foreign_key_constraint_enforced(temp_db_url: str) -> None:
    with pytest.raises(IntegrityError):
        with session_scope(temp_db_url) as session:
            session.add(
                Opportunity(
                    dedup_key=compute_dedup_key("Ghost Co", "Intern", "https://ghost.example"),
                    company_id="cmp_does_not_exist",
                    company_name="Ghost Co",
                    position="Intern",
                )
            )


def test_dashboard_metrics_report_real_counts_only(temp_db_url: str) -> None:
    with session_scope(temp_db_url) as session:
        empty = get_dashboard_metrics(session)
        assert empty["total_opportunities"] == 0
        assert empty["companies_researched"] == 0
        assert empty["applications_submitted"] == 0

        company = Company(
            dedup_key=compute_dedup_key("Test Labs", "testlabs.example"),
            name="Test Labs",
        )
        session.add(company)
        session.flush()
        session.add(
            Opportunity(
                dedup_key=compute_dedup_key("Test Labs", "ML Intern", "https://testlabs.example/ml"),
                company_id=company.id,
                company_name="Test Labs",
                position="ML Intern",
                relevance_score=85.0,
            )
        )

    with session_scope(temp_db_url) as session:
        updated = get_dashboard_metrics(session)
        assert updated["companies_researched"] == 1
        assert updated["total_opportunities"] == 1
        assert updated["relevant_opportunities"] == 1
        assert updated["applications_submitted"] == 0
