"""Milestone 10 Production Readiness, Security, Backup/Restore, Worker, and E2E Tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from app.agents.langgraph_manager import CareerManagerGraph
from app.config.settings import Settings
from app.database.models import Opportunity
from app.database.repositories.activity_repo import list_approval_requests
from app.database.repositories.application_repo import list_applications
from app.database.repositories.company_repo import list_companies
from app.database.repositories.recruiter_repo import list_recruiters
from app.database.session import dispose_engines, init_db, session_scope
from app.services.backup_service import (
    create_verified_backup,
    list_backups,
    restore_sqlite_backup,
)
from app.services.health_service import collect_system_health
from app.services.quota_tracker import check_quota_allowance, record_api_call
from app.utils.auth import hash_password, verify_password
from app.utils.upload_guard import validate_pdf_upload
from worker import run_worker


def test_password_hashing_and_dashboard_auth_gate(tmp_path: Path, monkeypatch) -> None:
    pw_hash = hash_password("StrongCareerPilot!2027")
    assert pw_hash.startswith("pbkdf2_sha256$")
    assert verify_password("StrongCareerPilot!2027", pw_hash) is True
    assert verify_password("wrong-password", pw_hash) is False
    assert verify_password("", pw_hash) is False

    project_root = Path(__file__).resolve().parents[1]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    db_url = f"sqlite:///{(tmp_path / 'auth.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DASHBOARD_AUTH_ENABLED", "true")
    monkeypatch.setenv("DASHBOARD_USERNAME", "saniya")
    monkeypatch.setenv("DASHBOARD_PASSWORD_HASH", pw_hash)

    from app.config.settings import get_settings

    get_settings.cache_clear()
    try:
        at = AppTest.from_file(str(project_root / "app" / "dashboard" / "main.py"), default_timeout=15)
        at.run()
        assert not at.exception
        # Login form rendered instead of overview dashboard
        assert any("Sign In" in t.value for t in at.title)
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_pdf_upload_guard_rejects_traversal_and_invalid_files() -> None:
    assert validate_pdf_upload(filename="../../my resume.pdf", data=b"%PDF-1.4\n%content", max_mb=5) == "my_resume"

    with pytest.raises(ValueError, match="Only .pdf"):
        validate_pdf_upload(filename="shell.exe", data=b"%PDF-1.4", max_mb=5)

    with pytest.raises(ValueError, match="%PDF-"):
        validate_pdf_upload(filename="fake.pdf", data=b"<html>not pdf</html>", max_mb=5)

    with pytest.raises(ValueError, match="maximum size"):
        validate_pdf_upload(filename="big.pdf", data=b"%PDF-" + b"x" * (2 * 1024 * 1024), max_mb=1)


def test_quota_tracker_warnings_and_hard_limit(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'quota.db').as_posix()}"
    init_db(database_url=url)
    cfg = Settings(database_url=url, nvidia_daily_call_limit=5, tavily_monthly_quota=10)
    try:
        with session_scope(url) as session:
            for _ in range(4):
                st = record_api_call(session, "nvidia", settings=cfg)
            assert st["used"] == 4
            assert st["approaching_limit"] is True
            assert check_quota_allowance(session, "nvidia", settings=cfg) is True

            record_api_call(session, "nvidia", settings=cfg)
            assert check_quota_allowance(session, "nvidia", settings=cfg) is False
    finally:
        dispose_engines()


def test_sqlite_backup_retention_and_restoration(tmp_path: Path) -> None:
    db_path = tmp_path / "source.db"
    url = f"sqlite:///{db_path.as_posix()}"
    cfg = Settings(database_url=url, data_dir=tmp_path / "data", backup_retention_count=2)
    init_db(settings=cfg, database_url=url)

    try:
        with session_scope(url) as session:
            CareerManagerGraph(session, settings=cfg).run_workflow(workflow_type="monthly", mode="mock")

        b1 = create_verified_backup(settings=cfg, label="b1")
        b2 = create_verified_backup(settings=cfg, label="b2")
        b3 = create_verified_backup(settings=cfg, label="b3")
        assert b1["integrity_ok"] and b2["integrity_ok"] and b3["integrity_ok"]
        # Retention=2 prunes older backups
        assert len(list_backups(settings=cfg)) == 2

        restored_path = tmp_path / "restored.db"
        assert restore_sqlite_backup(Path(b3["backup_path"]), restored_path) is True
        assert restored_path.exists()
    finally:
        dispose_engines()


def test_standalone_worker_and_system_health(tmp_path: Path, monkeypatch) -> None:
    db_url = f"sqlite:///{(tmp_path / 'worker.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    from app.config.settings import get_settings

    get_settings.cache_clear()
    try:
        rc = run_worker(poll_interval=0.2, max_seconds=1.2)
        assert rc == 0
        with session_scope(db_url) as session:
            health = collect_system_health(session)
            assert health["database_ok"] is True
            assert health["scheduler_running"] is False
            assert health["credentials"]["tavily_configured"] is False
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_end_to_end_m1_through_m10_pipeline(tmp_path: Path) -> None:
    """E2E validation: Discovery -> Eval -> Company/Recruiter -> Apps -> Approval -> Skill Gap -> Interview -> Market -> Report."""
    db_url = f"sqlite:///{(tmp_path / 'e2e.db').as_posix()}"
    cfg = Settings(database_url=db_url, data_dir=tmp_path / "data", app_timezone="Asia/Kolkata")
    init_db(settings=cfg, database_url=db_url)

    try:
        with session_scope(db_url) as session:
            wf = CareerManagerGraph(session, settings=cfg).run_workflow(
                workflow_type="daily",
                mode="mock",
                idempotency_key="e2e-m10-daily",
            )
            assert wf.status in ("completed", "awaiting_approval")
            assert len(session.query(Opportunity).all()) >= 1
            assert len(list_companies(session)) >= 1
            assert len(list_recruiters(session)) >= 1
            assert len(list_applications(session)) >= 1
            assert len(list_approval_requests(session, status="pending")) >= 1
    finally:
        dispose_engines()
