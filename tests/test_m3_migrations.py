"""Comprehensive tests for Milestone 3 additive, idempotent database migrations."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import inspect, text

from app.config.settings import PROJECT_ROOT, Settings
from app.database.migrations import ensure_m3_columns
from app.database.session import create_db_engine, dispose_engines, init_db

_LEGACY_M1_M2_SQL = """
PRAGMA foreign_keys=ON;
CREATE TABLE companies (
    id VARCHAR(64) NOT NULL PRIMARY KEY,
    dedup_key VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(200) NOT NULL,
    website_url VARCHAR(500) NOT NULL DEFAULT '',
    careers_url VARCHAR(500) NOT NULL DEFAULT '',
    domain VARCHAR(200) NOT NULL DEFAULT '',
    primary_products TEXT NOT NULL DEFAULT '',
    ai_ml_activities TEXT NOT NULL DEFAULT '',
    relevant_departments JSON NOT NULL DEFAULT '[]',
    recruitment_info TEXT NOT NULL DEFAULT '',
    hiring_signals JSON NOT NULL DEFAULT '[]',
    verification_status VARCHAR(40) NOT NULL DEFAULT 'needs_verification',
    source_urls JSON NOT NULL DEFAULT '[]',
    last_researched_at DATETIME,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL
);
CREATE INDEX ix_companies_dedup_key ON companies (dedup_key);
CREATE INDEX ix_companies_name ON companies (name);

CREATE TABLE opportunities (
    id VARCHAR(64) NOT NULL PRIMARY KEY,
    dedup_key VARCHAR(64) NOT NULL UNIQUE,
    company_id VARCHAR(64) REFERENCES companies(id) ON DELETE SET NULL,
    company_name VARCHAR(200) NOT NULL,
    position VARCHAR(250) NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL
);

CREATE TABLE recruiters (
    id VARCHAR(64) NOT NULL PRIMARY KEY,
    dedup_key VARCHAR(64) NOT NULL UNIQUE,
    company_id VARCHAR(64) REFERENCES companies(id) ON DELETE SET NULL,
    opportunity_id VARCHAR(64) REFERENCES opportunities(id) ON DELETE SET NULL,
    name VARCHAR(200) NOT NULL,
    role VARCHAR(200) NOT NULL DEFAULT '',
    company_name VARCHAR(200) NOT NULL DEFAULT '',
    public_profile_url VARCHAR(700) NOT NULL DEFAULT '',
    public_email VARCHAR(255) NOT NULL DEFAULT '',
    relevance_note TEXT NOT NULL DEFAULT '',
    discovered_at DATETIME NOT NULL,
    contact_status VARCHAR(60) NOT NULL DEFAULT 'Identified',
    source_note VARCHAR(300) NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL
);
CREATE INDEX ix_recruiters_dedup_key ON recruiters (dedup_key);
"""


def _create_legacy_db(db_path: Path) -> str:
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_LEGACY_M1_M2_SQL)
    conn.execute(
        "INSERT INTO companies (id, dedup_key, name, domain, created_at, updated_at) VALUES (?,?,?,?,?,?)",
        ("cmp_legacy1", "dk_cmp_1", "Legacy AI Lab", "legacy.example", "2026-12-21T00:00:00Z", "2026-12-21T00:00:00Z"),
    )
    conn.execute(
        "INSERT INTO opportunities (id, dedup_key, company_id, company_name, position, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        ("opp_legacy1", "dk_opp_1", "cmp_legacy1", "Legacy AI Lab", "ML Intern", "2026-12-21T00:00:00Z", "2026-12-21T00:00:00Z"),
    )
    conn.execute(
        "INSERT INTO recruiters (id, dedup_key, company_id, opportunity_id, name, company_name, discovered_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        ("rec_legacy1", "dk_rec_1", "cmp_legacy1", "opp_legacy1", "Asha Rao", "Legacy AI Lab", "2026-12-21T00:00:00Z", "2026-12-21T00:00:00Z", "2026-12-21T00:00:00Z"),
    )
    conn.commit()
    conn.close()
    return f"sqlite:///{db_path.as_posix()}"


def test_migration_on_fresh_database(tmp_path: Path) -> None:
    db_file = tmp_path / "fresh.db"
    url = f"sqlite:///{db_file.as_posix()}"
    tables = init_db(
        settings=Settings(_env_file=None, app_env="test", data_dir=tmp_path, logs_dir=tmp_path, database_url=url),
        database_url=url,
    )
    try:
        assert "company_research_history" in tables
        engine = create_db_engine(url)
        insp = inspect(engine)
        company_cols = {c["name"] for c in insp.get_columns("companies")}
        recruiter_cols = {c["name"] for c in insp.get_columns("recruiters")}
        assert {"organization_category", "company_priority_score", "research_status", "locations"}.issubset(company_cols)
        assert {"source_url", "verification_status", "relevance_score", "last_researched_at"}.issubset(recruiter_cols)
    finally:
        dispose_engines()


def test_migration_idempotent_three_runs_and_preserves_legacy_data(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    url = _create_legacy_db(db_path)
    engine = create_db_engine(url)
    try:
        res1 = ensure_m3_columns(engine)
        assert len(res1["added_columns"]) == 20  # 15 company + 5 recruiter
        assert res1["company_research_history_created"] is True

        res2 = ensure_m3_columns(engine)
        assert res2["added_columns"] == []
        assert res2["company_research_history_created"] is False

        res3 = ensure_m3_columns(engine)
        assert res3["added_columns"] == []
        assert res3["company_research_history_created"] is False

        # Verify existing rows, defaults, FKs, and indexes remain intact
        with engine.connect() as conn:
            cmp_row = conn.execute(
                text("SELECT name, organization_category, company_priority_score, research_status FROM companies WHERE id='cmp_legacy1'")
            ).one()
            assert cmp_row == ("Legacy AI Lab", "unknown", 0.0, "pending")

            rec_row = conn.execute(
                text("SELECT name, company_id, opportunity_id, verification_status, relevance_score FROM recruiters WHERE id='rec_legacy1'")
            ).one()
            assert rec_row == ("Asha Rao", "cmp_legacy1", "opp_legacy1", "needs_verification", 0.0)

            integrity = conn.execute(text("PRAGMA integrity_check")).fetchall()
            assert integrity == [("ok",)]

            fks = conn.execute(text("PRAGMA foreign_key_list(recruiters)")).fetchall()
            fk_tables = {row[2] for row in fks}
            assert {"companies", "opportunities"}.issubset(fk_tables)

            idx_names = {idx["name"] for idx in inspect(engine).get_indexes("companies")}
            assert {"ix_companies_dedup_key", "ix_companies_name", "ix_companies_company_priority_score"}.issubset(idx_names)
    finally:
        dispose_engines()


def test_migration_handles_partial_existing_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "partial.db"
    url = _create_legacy_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.execute("ALTER TABLE companies ADD COLUMN organization_category VARCHAR(40) NOT NULL DEFAULT 'startup'")
    conn.execute("ALTER TABLE recruiters ADD COLUMN source_url VARCHAR(700) NOT NULL DEFAULT ''")
    conn.commit()
    conn.close()

    engine = create_db_engine(url)
    try:
        res = ensure_m3_columns(engine)
        assert "companies.organization_category" not in res["added_columns"]
        assert "recruiters.source_url" not in res["added_columns"]
        assert "companies.company_priority_score" in res["added_columns"]
        assert "recruiters.relevance_score" in res["added_columns"]
    finally:
        dispose_engines()


def test_migration_on_copy_of_backup_database(tmp_path: Path) -> None:
    backup_src = PROJECT_ROOT / "data" / "backups" / "career_pilot_pre_m3_20261222.db"
    if not backup_src.exists():
        pytest.skip("Pre-M3 backup not present in this environment.")

    test_copy = tmp_path / "backup_copy.db"
    shutil.copy2(backup_src, test_copy)
    url = f"sqlite:///{test_copy.as_posix()}"
    engine = create_db_engine(url)
    try:
        res1 = ensure_m3_columns(engine)
        res2 = ensure_m3_columns(engine)
        assert len(res1["added_columns"]) == 20
        assert res1["company_research_history_created"] is True
        assert res2["added_columns"] == []

        with engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM user_profiles")).scalar() == 1
            assert conn.execute(text("SELECT COUNT(*) FROM agent_executions")).scalar() >= 1
            assert conn.execute(text("SELECT COUNT(*) FROM system_state")).scalar() >= 3
            assert conn.execute(text("PRAGMA integrity_check")).fetchall() == [("ok",)]
    finally:
        dispose_engines()


def test_migration_failure_rolls_back_without_corrupting_existing_data(tmp_path: Path) -> None:
    db_path = tmp_path / "rollback.db"
    url = _create_legacy_db(db_path)
    engine = create_db_engine(url)
    try:
        with patch(
            "app.database.migrations._M3_COMPANY_COLUMNS",
            (
                ("organization_category", "VARCHAR(40) NOT NULL DEFAULT 'unknown'", True),
                ("bad col", "INVALID SQL TYPE (((", False),
            ),
        ):
            with pytest.raises(Exception):
                ensure_m3_columns(engine)

        # Transactional DDL in SQLite should have rolled back `organization_category` too
        cols = {c["name"] for c in inspect(engine).get_columns("companies")}
        assert "organization_category" not in cols

        with engine.connect() as conn:
            name = conn.execute(text("SELECT name FROM companies WHERE id='cmp_legacy1'")).scalar()
            assert name == "Legacy AI Lab"
            assert conn.execute(text("PRAGMA integrity_check")).fetchall() == [("ok",)]
    finally:
        dispose_engines()
