"""Comprehensive Milestone 8 tests: Interview Prep, DSA Practice, Mock Evaluation, Market Intelligence & Reports."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

from app.config.settings import Settings
from app.database.migrations import ensure_m8_tables
from app.database.models import Opportunity
from app.database.repositories.company_repo import create_company
from app.database.repositories.interview_repo import (
    list_dsa_problems,
    update_dsa_practice_status,
    update_roadmap_task_status,
)
from app.database.repositories.resume_repo import create_resume_version
from app.database.session import dispose_engines, init_db, session_scope
from app.services.interview_prep.dsa_bank import seed_dsa_catalog
from app.services.interview_prep.pipeline import InterviewPrepEngine
from app.services.market_intelligence.analyzer import MarketIntelligenceEngine
from app.utils.security import compute_dedup_key


def _setup_db(tmp_path: Path, name: str) -> str:
    db_path = tmp_path / name
    url = f"sqlite:///{db_path.as_posix()}"
    init_db(database_url=url)
    return url


def test_m8_migration_idempotency(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m8_mig.db")
    engine = create_engine(url)
    try:
        r1 = ensure_m8_tables(engine)
        r2 = ensure_m8_tables(engine)
        assert r1["m8_tables_verified"] is True
        assert r2["m8_tables_verified"] is True
        insp = inspect(engine)
        for tbl in (
            "interview_sessions",
            "interview_questions",
            "dsa_practice_records",
            "prep_roadmap_tasks",
            "market_observations",
            "market_reports",
        ):
            assert insp.has_table(tbl)
    finally:
        engine.dispose()
        dispose_engines()


def test_mock_interview_grounding_evaluation_and_roadmap(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m8_iv.db")
    cfg = Settings(database_url=url, app_timezone="Asia/Kolkata")
    try:
        with session_scope(url) as session:
            comp = create_company(
                session,
                name="Vertex AI India",
                website_url="https://vertex.example.test",
                ai_ml_activities="Agentic AI and RAG evaluation",
            )
            opp = Opportunity(
                dedup_key=compute_dedup_key("opp", "vertex", "rag-intern"),
                company_id=comp.id,
                company_name="Vertex AI India",
                position="GenAI & RAG Intern",
                description="Build RAG pipelines in Python.",
                official_apply_url="https://vertex.example.test/apply",
                source_url="https://vertex.example.test/apply",
            )
            session.add(opp)
            session.flush()

            create_resume_version(
                session,
                version_label="v1-genai",
                extracted_skills=["Python", "LangGraph", "RAG"],
                extracted_projects=["GENESIS multi-agent auditing system"],
                parse_status="manual",
                set_active=True,
            )

            engine = InterviewPrepEngine(settings=cfg)
            ivs, qs = engine.start_mock_session(session, opportunity_id=opp.id, difficulty="medium")
            assert len(qs) == 9
            assert any("GENESIS" in q.user_project_ref for q in qs)
            assert any(q.source_evidence == "https://vertex.example.test/apply" for q in qs)

            # Evaluate strong answer vs weak brief answer
            q_rag = next(q for q in qs if q.category == "technical_fundamentals")
            ev_good = engine.submit_and_evaluate_answer(
                session,
                question_id=q_rag.id,
                user_answer=(
                    "First, RAG uses chunking and embeddings for vector retrieval to fit relevant facts into the context window. "
                    "Because of grounding and faithfulness checks, it reduces hallucination compared to parametric weights, "
                    "and reranking mitigates retrieval failures."
                ),
            )
            assert ev_good.score >= 75.0
            assert ev_good.evaluation_status == "concept_demonstrated"
            assert "employability" in ev_good.disclaimer.lower()

            q_prog = next(q for q in qs if q.category == "programming_concepts")
            ev_weak = engine.submit_and_evaluate_answer(
                session,
                question_id=q_prog.id,
                user_answer="Too short",
            )
            assert ev_weak.score == 0.0
            assert ev_weak.evaluation_status == "needs_practice"
            assert "Python & Java" in (ivs.weak_topics or [])

            tasks = engine.build_personalized_roadmap(session, max_daily_tasks=3)
            assert len(tasks) >= 1
            done_t = update_roadmap_task_status(session, tasks[0].id, "completed")
            assert done_t.status == "completed"
    finally:
        dispose_engines()


def test_dsa_catalog_and_completion_guard(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m8_dsa.db")
    try:
        with session_scope(url) as session:
            seeded = seed_dsa_catalog(session)
            assert len(seeded) == 13
            # Idempotent re-seed
            seed_dsa_catalog(session)
            all_items = list_dsa_problems(session)
            assert len(all_items) == 13
            assert all(item.language == "Java" for item in all_items)

            first = all_items[0]
            with pytest.raises(ValueError, match="without solution notes"):
                update_dsa_practice_status(session, first.id, status="completed")

            update_dsa_practice_status(
                session,
                first.id,
                status="completed",
                user_solution_notes="Implemented Kadane's algorithm in Java in O(n) time, O(1) space.",
            )
            assert first.status == "completed"
    finally:
        dispose_engines()


def test_market_intelligence_insufficient_vs_sufficient_and_reports(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m8_mkt.db")
    try:
        with session_scope(url) as session:
            engine = MarketIntelligenceEngine()

            # 0 observations -> Insufficient
            empty_sum = engine.analyze_market(session)
            assert empty_sum.sample_size == 0
            assert empty_sum.is_sufficient_sample is False
            assert empty_sum.confidence == "Insufficient"

            # Add 5 opportunities -> sufficient directional sample
            for idx in range(5):
                session.add(
                    Opportunity(
                        dedup_key=compute_dedup_key("opp", f"comp{idx}", f"role{idx}"),
                        company_name=f"IIT Research Lab {idx}" if idx == 0 else f"AI Startup {idx}",
                        position="Generative AI & Python Intern",
                        description="Requires Python, RAG, LLM, and LangGraph.",
                        location="Noida" if idx < 3 else "Remote",
                        duration="2 months",
                        stipend="25000/month",
                        official_apply_url=f"https://example.test/job/{idx}",
                        source_url=f"https://example.test/job/{idx}",
                        deadline=date.today() + timedelta(days=3),
                    )
                )
            session.flush()

            wk = engine.generate_market_report(session, report_type="weekly")
            mo = engine.generate_market_report(session, report_type="monthly")
            assert wk.sample_size == 5
            assert wk.is_sufficient_sample is True
            assert mo.metrics["research_and_gov_count"] >= 1
            assert len(wk.recommendations) >= 1
    finally:
        dispose_engines()
