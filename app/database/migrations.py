"""Safe, additive, idempotent database schema migrations for Milestone 3+.

Works on both SQLite (local) and PostgreSQL-compatible engines without dropping
tables, renaming columns, or overwriting existing M1/M2 records.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sqlalchemy import Engine, inspect, text

from app.database.models import CompanyResearchHistory, RecruiterOpportunityLink

# (column_name, sql_definition_with_default, create_index)
_M3_COMPANY_COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("organization_category", "VARCHAR(40) NOT NULL DEFAULT 'unknown'", True),
    ("locations", "JSON NOT NULL DEFAULT '[]'", False),
    ("headquarters_location", "VARCHAR(200) NOT NULL DEFAULT ''", False),
    ("research_activities", "TEXT NOT NULL DEFAULT ''", False),
    ("technical_domains", "JSON NOT NULL DEFAULT '[]'", False),
    ("internship_availability", "VARCHAR(40) NOT NULL DEFAULT 'unknown'", True),
    ("internship_information", "TEXT NOT NULL DEFAULT ''", False),
    ("internship_last_checked_at", "DATETIME", False),
    ("company_priority_score", "FLOAT NOT NULL DEFAULT 0.0", True),
    ("company_score_breakdown", "JSON NOT NULL DEFAULT '{}'", False),
    ("company_score_explanation", "TEXT NOT NULL DEFAULT ''", False),
    ("company_score_updated_at", "DATETIME", False),
    ("research_status", "VARCHAR(40) NOT NULL DEFAULT 'pending'", True),
    ("research_last_error", "TEXT NOT NULL DEFAULT ''", False),
    ("research_version", "INTEGER NOT NULL DEFAULT 1", False),
)

_M3_RECRUITER_COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("source_url", "VARCHAR(700) NOT NULL DEFAULT ''", False),
    ("verification_status", "VARCHAR(40) NOT NULL DEFAULT 'needs_verification'", True),
    ("relevance_score", "FLOAT NOT NULL DEFAULT 0.0", True),
    ("last_researched_at", "DATETIME", False),
    ("research_notes", "TEXT NOT NULL DEFAULT ''", False),
)


def _add_missing_columns(
    engine: Engine,
    table_name: str,
    columns: tuple[tuple[str, str, bool], ...],
) -> list[str]:
    """Inspect `table_name` and add any missing columns + indexes inside one transaction."""
    inspector = inspect(engine)
    if not inspector.has_table(table_name):
        return []

    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    existing_indexes = {idx["name"] for idx in inspector.get_indexes(table_name)}
    added: list[str] = []

    with engine.begin() as conn:
        use_savepoint = engine.dialect.name == "sqlite"
        if use_savepoint:
            conn.exec_driver_sql("SAVEPOINT m3_col_migration")
        try:
            for col_name, col_def, needs_index in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))
                    added.append(f"{table_name}.{col_name}")
                if needs_index:
                    idx_name = f"ix_{table_name}_{col_name}"
                    if idx_name not in existing_indexes:
                        conn.execute(
                            text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table_name} ({col_name})")
                        )
                        existing_indexes.add(idx_name)
        except Exception:
            if use_savepoint:
                conn.exec_driver_sql("ROLLBACK TO SAVEPOINT m3_col_migration")
                conn.exec_driver_sql("RELEASE SAVEPOINT m3_col_migration")
            raise
        if use_savepoint:
            conn.exec_driver_sql("RELEASE SAVEPOINT m3_col_migration")
    return added


def ensure_m3_columns(engine: Engine) -> dict[str, object]:
    """Idempotently apply Milestone 3 additive columns, indexes, and research-history table.

    Returns a factual summary of added columns and tables created.
    """
    added_columns: list[str] = []
    added_columns.extend(_add_missing_columns(engine, "companies", _M3_COMPANY_COLUMNS))
    added_columns.extend(_add_missing_columns(engine, "recruiters", _M3_RECRUITER_COLUMNS))

    inspector = inspect(engine)
    history_created = False
    if not inspector.has_table(CompanyResearchHistory.__tablename__):
        CompanyResearchHistory.__table__.create(bind=engine, checkfirst=True)
        history_created = True

    return {
        "added_columns": added_columns,
        "company_research_history_created": history_created,
    }


_M4_EMAIL_COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("parent_email_id", "VARCHAR(64)", True),
    ("follow_up_eligible", "BOOLEAN NOT NULL DEFAULT 1", False),
    ("follow_up_due_at", "DATETIME", False),
    ("reply_received_at", "DATETIME", False),
    ("recipient_source", "VARCHAR(120) NOT NULL DEFAULT ''", False),
    ("notes", "TEXT NOT NULL DEFAULT ''", False),
    ("is_mock", "BOOLEAN NOT NULL DEFAULT 0", False),
)


def ensure_m3_phase6_tables(engine: Engine) -> dict[str, bool]:
    """Idempotently create Phase 6 relationship tables if missing."""
    inspector = inspect(engine)
    created = False
    if not inspector.has_table(RecruiterOpportunityLink.__tablename__):
        RecruiterOpportunityLink.__table__.create(bind=engine, checkfirst=True)
        created = True
    return {"recruiter_opportunity_links_created": created}


_M5_NETWORKING_COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("dedup_key", "VARCHAR(255)", True),
    ("company_id", "VARCHAR(64)", True),
    ("parent_networking_id", "VARCHAR(64)", True),
    ("public_profile_url", "VARCHAR(500)", False),
    ("follow_up_eligible", "BOOLEAN NOT NULL DEFAULT 0", False),
    ("follow_up_due_at", "DATETIME", False),
    ("manually_sent_at", "DATETIME", False),
    ("reply_received_at", "DATETIME", False),
    ("evidence_sources", "JSON NOT NULL DEFAULT '[]'", False),
    ("is_mock", "BOOLEAN NOT NULL DEFAULT 0", False),
)


def ensure_m4_columns(engine: Engine) -> dict[str, object]:
    """Idempotently add Milestone 4 outreach tracking columns to `email_records`."""
    added = _add_missing_columns(engine, "email_records", _M4_EMAIL_COLUMNS)
    return {"added_columns": added}


_M6_APPLICATION_COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("source_url", "VARCHAR(700) NOT NULL DEFAULT ''", False),
    ("source_type", "VARCHAR(60) NOT NULL DEFAULT 'manual'", False),
    ("approval_status", "VARCHAR(40) NOT NULL DEFAULT 'pending'", True),
    ("eligibility_status", "VARCHAR(40) NOT NULL DEFAULT 'needs_verification'", True),
    ("eligibility_details", "JSON NOT NULL DEFAULT '{}'", False),
    ("resume_match_score", "FLOAT", False),
    ("resume_match_details", "JSON NOT NULL DEFAULT '{}'", False),
    ("cover_letter_draft", "TEXT NOT NULL DEFAULT ''", False),
    ("preparation_package", "JSON NOT NULL DEFAULT '{}'", False),
    ("documents_checklist", "JSON NOT NULL DEFAULT '[]'", False),
    ("reminder_sent_offsets", "JSON NOT NULL DEFAULT '[]'", False),
    ("is_mock", "BOOLEAN NOT NULL DEFAULT 0", False),
)


def ensure_m5_columns(engine: Engine) -> dict[str, object]:
    """Idempotently add Milestone 5 LinkedIn networking columns to `networking_history`."""
    added = _add_missing_columns(engine, "networking_history", _M5_NETWORKING_COLUMNS)
    return {"added_columns": added}


_M7_RESUME_COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("is_active", "BOOLEAN NOT NULL DEFAULT 0", True),
    ("is_archived", "BOOLEAN NOT NULL DEFAULT 0", False),
    ("page_count", "INTEGER NOT NULL DEFAULT 0", False),
    ("parse_status", "VARCHAR(40) NOT NULL DEFAULT 'pending'", False),
    ("parse_warnings", "JSON NOT NULL DEFAULT '[]'", False),
    ("extracted_sections", "JSON NOT NULL DEFAULT '{}'", False),
    ("extracted_certifications", "JSON NOT NULL DEFAULT '[]'", False),
    ("extracted_achievements", "JSON NOT NULL DEFAULT '[]'", False),
    ("quality_score", "FLOAT", False),
    ("quality_report", "JSON NOT NULL DEFAULT '{}'", False),
    ("ats_report", "JSON NOT NULL DEFAULT '{}'", False),
)

_M7_SKILL_COLUMNS: tuple[tuple[str, str, bool], ...] = (
    ("evidence_status", "VARCHAR(40) NOT NULL DEFAULT 'missing'", False),
    ("learning_status", "VARCHAR(40) NOT NULL DEFAULT 'not_started'", False),
    ("evidence_notes", "TEXT NOT NULL DEFAULT ''", False),
    ("priority_score", "FLOAT NOT NULL DEFAULT 0.0", False),
    ("roadmap_details", "JSON NOT NULL DEFAULT '{}'", False),
)


def ensure_m6_columns(engine: Engine) -> dict[str, object]:
    """Idempotently add Milestone 6 application columns and status history table."""
    from app.database.base import Base
    import app.database.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    added = _add_missing_columns(engine, "applications", _M6_APPLICATION_COLUMNS)
    return {"added_columns": added}


def ensure_m7_columns(engine: Engine) -> dict[str, object]:
    """Idempotently add Milestone 7 resume/skill columns and resume_analysis_history table."""
    from app.database.base import Base
    import app.database.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    added_res = _add_missing_columns(engine, "resume_versions", _M7_RESUME_COLUMNS)
    added_skl = _add_missing_columns(engine, "skills", _M7_SKILL_COLUMNS)
    return {"added_resume_columns": added_res, "added_skill_columns": added_skl}


def ensure_m8_tables(engine: Engine) -> dict[str, object]:
    """Idempotently create Milestone 8 interview preparation and market intelligence tables."""
    from app.database.base import Base
    import app.database.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    return {"m8_tables_verified": True}


def ensure_m9_tables(engine: Engine) -> dict[str, object]:
    """Idempotently create Milestone 9 LangGraph workflow & APScheduler tables."""
    from app.database.base import Base
    import app.database.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    return {"m9_tables_verified": True}


def backup_sqlite_database(source_path: Path, backup_path: Path) -> Path:
    """Create a consistent online backup of a SQLite database file."""
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(source_path))
    dst_conn = sqlite3.connect(str(backup_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    return backup_path
