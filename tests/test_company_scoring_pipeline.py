"""Integration tests for CompanyScoringPipeline, recalculation triggers, and rollback safety."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.config.settings import Settings
from app.database.models import Opportunity
from app.database.repositories.activity_repo import list_agent_executions, set_system_flag
from app.database.repositories.company_repo import (
    create_company,
    get_company_by_id,
    update_company,
)
from app.database.repositories.profile_repo import update_profile
from app.database.session import dispose_engines, session_scope
from app.services.company_scoring.pipeline import CompanyScoringPipeline
from app.utils.security import compute_dedup_key


def _test_settings(tmp_path: Path, db_url: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        data_dir=tmp_path / "data",
        logs_dir=tmp_path / "logs",
        database_url=db_url,
    )


def test_scoring_pipeline_persists_skips_unchanged_and_recalculates_on_changes(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    pipeline = CompanyScoringPipeline(settings=cfg)
    t0 = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)

    with session_scope(temp_db_url) as session:
        c = create_company(
            session,
            name="Noida AI Systems",
            website_url="https://noidaai.in",
            careers_url="https://noidaai.in/careers",
            organization_category="startup",
            verification_status="verified",
            locations=["Noida"],
            technical_domains=["Generative AI", "RAG", "Python"],
            ai_ml_activities="Building RAG and Agentic AI workflows.",
            source_urls=["https://noidaai.in", "https://noidaai.in/careers"],
            last_researched_at=t0,
        )
        cid = c.id

        # 1. Initial scoring
        r1 = pipeline.score_companies(session, [cid], now_utc=t0)
        assert r1.companies_updated == 1
        assert r1.companies_skipped_unchanged == 0

        # 2. Second run with unchanged inputs skips via dependency fingerprint
        r2 = pipeline.score_companies(session, [cid], now_utc=t0)
        assert r2.companies_updated == 0
        assert r2.companies_skipped_unchanged == 1

        # 3. Updating user preferences invalidates fingerprint and triggers recalculation
        update_profile(session, {"primary_interests": ["Robotics", "C++"]})
        r3 = pipeline.score_companies(session, [cid], now_utc=t0)
        assert r3.companies_updated == 1

        # 4. Updating company info invalidates fingerprint and triggers recalculation
        update_company(session, cid, {"internship_availability": "confirmed_available", "internship_information": "Paid 2-month B.Tech CSE internship."})
        r4 = pipeline.score_companies(session, [cid], now_utc=t0)
        assert r4.companies_updated == 1

        # 5. Adding linked opportunity updates fingerprint & separate opportunity fit summary
        session.add(
            Opportunity(
                dedup_key=compute_dedup_key("Noida AI Systems", "GenAI Intern", "https://noidaai.in/jobs/1"),
                company_id=cid,
                company_name="Noida AI Systems",
                position="GenAI Intern",
                relevance_score=91.5,
            )
        )
        session.flush()
        r5 = pipeline.score_companies(session, [cid], now_utc=t0)
        assert r5.companies_updated == 1

    dispose_engines()
    with session_scope(temp_db_url) as session:
        reloaded = get_company_by_id(session, cid)
        assert reloaded is not None
        assert reloaded.company_priority_score > 0
        assert reloaded.company_score_breakdown["linked_opportunity_fit"]["best_opportunity_score"] == 91.5
        assert reloaded.company_score_updated_at is not None


def test_scoring_pipeline_respects_pause_flag(temp_db_url: str, tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    pipeline = CompanyScoringPipeline(settings=cfg)
    with session_scope(temp_db_url) as session:
        create_company(session, name="Paused Co", website_url="https://paused.in")
        set_system_flag(session, "system_paused", "true")
        res = pipeline.score_companies(session)
        assert res.paused is True
        assert res.companies_updated == 0
        execs = list_agent_executions(session, agent_name="company_scoring")
        assert execs[0].execution_status == "skipped"


def test_failed_scoring_preserves_existing_valid_score_and_timestamp(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    pipeline = CompanyScoringPipeline(settings=cfg)
    t0 = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)

    with session_scope(temp_db_url) as session:
        c = create_company(
            session,
            name="Stable Score Co",
            website_url="https://stable.in",
            locations=["Noida"],
            technical_domains=["Python", "Generative AI"],
            ai_ml_activities="Generative AI systems.",
            verification_status="verified",
            last_researched_at=t0,
        )
        cid = c.id
        pipeline.score_companies(session, [cid], now_utc=t0)
        initial_score = c.company_priority_score
        initial_ts = c.company_score_updated_at

    # Force a scoring failure while force_recalculate=True
    with patch(
        "app.services.company_scoring.pipeline.evaluate_company_priority",
        side_effect=RuntimeError("simulated scoring failure"),
    ):
        with session_scope(temp_db_url) as session:
            res = pipeline.score_companies(session, [cid], force_recalculate=True)
            assert res.companies_failed == 1
            assert res.companies_updated == 0

    with session_scope(temp_db_url) as session:
        after = get_company_by_id(session, cid)
        assert after is not None
        assert after.company_priority_score == initial_score
        assert after.company_score_updated_at is not None
        assert after.company_score_updated_at.replace(tzinfo=timezone.utc) == initial_ts


def test_database_persistence_error_rolls_back_atomically(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    pipeline = CompanyScoringPipeline(settings=cfg)
    with session_scope(temp_db_url) as session:
        c = create_company(session, name="Rollback Co", website_url="https://rollback.in")
        cid = c.id

    with patch(
        "app.services.company_scoring.pipeline.update_company_score",
        side_effect=SQLAlchemyError("simulated db write error"),
    ):
        with session_scope(temp_db_url) as session:
            res = pipeline.score_companies(session, [cid])
            assert res.companies_failed == 1

    with session_scope(temp_db_url) as session:
        after = get_company_by_id(session, cid)
        assert after is not None
        assert after.company_priority_score == 0.0
        assert after.company_score_updated_at is None
