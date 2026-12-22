"""Comprehensive tests for M3 Phase 6 Recruiter-Company & Opportunity Relationship Mapping."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.config.settings import PROJECT_ROOT, Settings
from app.database.migrations import ensure_m3_columns, ensure_m3_phase6_tables
from app.database.models import Opportunity, RecruiterOpportunityLink
from app.database.repositories.activity_repo import list_agent_executions, set_system_flag
from app.database.repositories.company_repo import create_company
from app.database.repositories.recruiter_repo import create_recruiter
from app.database.repositories.relationship_repo import (
    list_links_for_company,
    list_links_for_opportunity,
    list_links_for_recruiter,
    upsert_relationship_link,
)
from app.database.session import create_db_engine, dispose_engines, init_db, session_scope
from app.services.relationship_mapping.matcher import evaluate_recruiter_opportunity_match
from app.services.relationship_mapping.pipeline import RelationshipMappingEngine
from app.utils.security import compute_dedup_key


# ---------------------------------------------------------------------------
# Migration & schema tests
# ---------------------------------------------------------------------------
def test_phase6_migration_fresh_existing_and_idempotent(tmp_path: Path) -> None:
    # 1. Fresh DB
    fresh_url = f"sqlite:///{(tmp_path / 'fresh.db').as_posix()}"
    tables = init_db(
        settings=Settings(_env_file=None, app_env="test", data_dir=tmp_path, logs_dir=tmp_path, database_url=fresh_url),
        database_url=fresh_url,
    )
    assert "recruiter_opportunity_links" in tables
    dispose_engines()

    # 2. Existing pre-M3 backup DB copy -> upgrade through M3 P2 + P6 idempotently
    backup_src = PROJECT_ROOT / "data" / "backups" / "career_pilot_pre_m3_20261222.db"
    if backup_src.exists():
        copy_path = tmp_path / "existing_copy.db"
        shutil.copy2(backup_src, copy_path)
        url = f"sqlite:///{copy_path.as_posix()}"
        engine = create_db_engine(url)
        try:
            ensure_m3_columns(engine)
            r1 = ensure_m3_phase6_tables(engine)
            r2 = ensure_m3_phase6_tables(engine)
            r3 = ensure_m3_phase6_tables(engine)
            assert r1["recruiter_opportunity_links_created"] is True
            assert r2["recruiter_opportunity_links_created"] is False
            assert r3["recruiter_opportunity_links_created"] is False
            with engine.connect() as conn:
                assert conn.execute(text("SELECT COUNT(*) FROM user_profiles")).scalar() == 1
                assert conn.execute(text("PRAGMA integrity_check")).fetchall() == [("ok",)]
        finally:
            dispose_engines()


# ---------------------------------------------------------------------------
# Repository & constraint tests
# ---------------------------------------------------------------------------
def test_cross_company_rejection_and_cascade_delete(temp_db_url: str) -> None:
    with session_scope(temp_db_url) as session:
        c1 = create_company(session, name="Co One", website_url="https://co1.in", domain="co1.in")
        c2 = create_company(session, name="Co Two", website_url="https://co2.in", domain="co2.in")
        r1 = create_recruiter(session, name="Rec One", role="Technical Recruiter", company_name="Co One", company_id=c1.id)
        opp2 = Opportunity(
            dedup_key=compute_dedup_key("Co Two", "ML Intern", "https://co2.in/jobs/1"),
            company_id=c2.id,
            company_name="Co Two",
            position="ML Intern",
        )
        opp1 = Opportunity(
            dedup_key=compute_dedup_key("Co One", "ML Intern", "https://co1.in/jobs/1"),
            company_id=c1.id,
            company_name="Co One",
            position="ML Intern",
        )
        session.add_all([opp1, opp2])
        session.flush()

        # Cross-company link must be rejected
        with pytest.raises(ValueError, match="Cross-company"):
            upsert_relationship_link(
                session,
                recruiter_id=r1.id,
                opportunity_id=opp2.id,
                company_id=c1.id,
                relationship_type="university_hiring_match",
                confidence_level="medium",
                match_score=75.0,
            )

        # Valid same-company link created
        link, created = upsert_relationship_link(
            session,
            recruiter_id=r1.id,
            opportunity_id=opp1.id,
            company_id=c1.id,
            relationship_type="university_hiring_match",
            confidence_level="medium",
            match_score=78.0,
        )
        assert created is True
        assert len(list_links_for_opportunity(session, opp1.id)) == 1
        assert len(list_links_for_recruiter(session, r1.id)) == 1
        assert len(list_links_for_company(session, c1.id)) == 1

        # Deleting opportunity cascades and removes the link (no orphaned relationship)
        session.delete(opp1)
        session.flush()
        assert list_links_for_recruiter(session, r1.id) == []


# ---------------------------------------------------------------------------
# Deterministic matcher rules
# ---------------------------------------------------------------------------
def test_matcher_rules_and_exclusions() -> None:
    opp_ai = {
        "id": "opp_ai",
        "company_id": "cmp_1",
        "position": "Generative AI & RAG Intern",
        "description": "Build multi-agent LLM and RAG workflows in Python.",
        "required_skills": ["Python", "Generative AI", "RAG", "LLM"],
        "source_url": "https://acme.in/internships/genai",
        "official_apply_url": "https://acme.in/internships/genai",
    }
    opp_fe = {
        "id": "opp_fe",
        "company_id": "cmp_1",
        "position": "Frontend React UI Intern",
        "description": "Build React and CSS dashboards.",
        "required_skills": ["React", "CSS", "Frontend"],
        "source_url": "https://acme.in/internships/fe",
        "official_apply_url": "https://acme.in/internships/fe",
    }

    # 1. Explicit role contact on exact programme page -> explicit_role_contact & is_confirmed=True
    rec_explicit = {
        "id": "rec_exp",
        "company_id": "cmp_1",
        "name": "Kavita Menon",
        "role": "University Internship Coordinator",
        "source_url": "https://acme.in/internships/genai",
        "verification_status": "verified",
        "relevance_note": "Coordinates GenAI internships.",
        "research_notes": "",
    }
    m_exp = evaluate_recruiter_opportunity_match(recruiter=rec_explicit, opportunity=opp_ai)
    assert m_exp is not None
    assert m_exp.relationship_type == "explicit_role_contact"
    assert m_exp.is_confirmed is True
    assert m_exp.confidence_level == "high"

    # 2. AI/ML Lead matches GenAI Intern (domain overlap) but NOT Frontend React Intern
    rec_ai_lead = {
        "id": "rec_lead",
        "company_id": "cmp_1",
        "name": "Arjun Rao",
        "role": "Generative AI Lead",
        "source_url": "https://acme.in/team",
        "verification_status": "verified",
        "relevance_note": "Leads RAG and LLM systems in Python.",
        "research_notes": "",
    }
    m_ai = evaluate_recruiter_opportunity_match(recruiter=rec_ai_lead, opportunity=opp_ai)
    m_fe = evaluate_recruiter_opportunity_match(recruiter=rec_ai_lead, opportunity=opp_fe)
    assert m_ai is not None
    assert m_ai.relationship_type == "department_or_domain_match"
    assert m_ai.is_confirmed is False
    assert m_fe is None  # Unrelated specialization rejected

    # 3. Non-hiring role excluded
    rec_sales = {
        "id": "rec_sales",
        "company_id": "cmp_1",
        "name": "Vikram B",
        "role": "VP of Enterprise Sales",
        "verification_status": "verified",
        "relevance_note": "",
        "research_notes": "",
    }
    assert evaluate_recruiter_opportunity_match(recruiter=rec_sales, opportunity=opp_ai) is None

    # 4. Outdated bio excluded
    rec_old = {
        "id": "rec_old",
        "company_id": "cmp_1",
        "name": "Old Contact",
        "role": "Technical Recruiter",
        "verification_status": "needs_verification",
        "relevance_note": "",
        "research_notes": "Source contains outdated/former role indicators.",
    }
    assert evaluate_recruiter_opportunity_match(recruiter=rec_old, opportunity=opp_ai) is None

    # 5. Conflicting affiliation -> conservative needs_verification / low
    rec_conflict = {
        "id": "rec_conf",
        "company_id": "cmp_1",
        "name": "Conflicted Contact",
        "role": "Technical Recruiter",
        "verification_status": "needs_verification",
        "relevance_note": "",
        "research_notes": "Conflicting company affiliation detected.",
    }
    m_conf = evaluate_recruiter_opportunity_match(recruiter=rec_conflict, opportunity=opp_ai)
    assert m_conf is not None
    assert m_conf.relationship_type == "needs_verification"
    assert m_conf.confidence_level == "low"
    assert m_conf.is_confirmed is False


# ---------------------------------------------------------------------------
# End-to-end pipeline: backfill, multi-opportunity scoring, dedup, pause, rollback
# ---------------------------------------------------------------------------
def test_pipeline_backfill_ambiguous_rejection_multi_opp_and_idempotency(
    temp_db_url: str,
) -> None:
    engine = RelationshipMappingEngine()

    with session_scope(temp_db_url) as session:
        c_acme = create_company(
            session, name="Acme AI", website_url="https://acme.in", domain="acme.in"
        )
        # Two companies sharing normalized name "Apex" to test ambiguous-name rejection
        c_apex1 = create_company(
            session, name="Apex", website_url="https://apex-one.in", domain="apex-one.in"
        )
        c_apex2 = create_company(
            session, name="Apex!", website_url="https://apex-two.in", domain="apex-two.in"
        )

        # Unlinked opportunity matching acme.in via subdomain (careers.acme.in)
        opp_ai = Opportunity(
            dedup_key=compute_dedup_key("Acme AI", "GenAI Intern", "https://careers.acme.in/genai"),
            company_id=None,
            company_name="Acme AI",
            position="Generative AI Intern",
            description="RAG and LLM systems in Python.",
            required_skills=["Python", "RAG", "LLM"],
            official_apply_url="https://careers.acme.in/genai",
            source_url="https://careers.acme.in/genai",
        )
        opp_py = Opportunity(
            dedup_key=compute_dedup_key("Acme AI", "Python Backend Intern", "https://careers.acme.in/py"),
            company_id=c_acme.id,
            company_name="Acme AI",
            position="Python Backend Intern",
            description="Backend APIs in Python and FastAPI.",
            required_skills=["Python", "FastAPI"],
            official_apply_url="https://careers.acme.in/py",
            source_url="https://careers.acme.in/py",
        )
        # Ambiguous opportunity with no domain match and two "apex" companies
        opp_amb = Opportunity(
            dedup_key=compute_dedup_key("Apex", "AI Intern", "https://portal.example/apex"),
            company_id=None,
            company_name="Apex",
            position="AI Intern",
            source_url="https://portal.example/apex",
        )
        session.add_all([opp_ai, opp_py, opp_amb])
        session.flush()

        rec_ta = create_recruiter(
            session,
            name="Ananya Verma",
            role="Technical Recruiter",
            company_name="Acme AI",
            company_id=c_acme.id,
            source_url="https://acme.in/team",
            verification_status="verified",
            relevance_note="Recruits for Generative AI, RAG, and Python internships.",
        )
        acme_id, opp_ai_id, opp_py_id, opp_amb_id, rec_id = (
            c_acme.id,
            opp_ai.id,
            opp_py.id,
            opp_amb.id,
            rec_ta.id,
        )

        # Run 1
        r1 = engine.run_mapping(session)
        assert r1.opportunities_linked_to_companies == 1
        assert r1.ambiguous_opportunities_skipped == 1
        assert r1.links_created == 2

        # Run 2 is completely idempotent
        r2 = engine.run_mapping(session)
        assert r2.links_created == 0
        assert r2.links_updated == 0
        assert r2.links_unchanged == 2

    dispose_engines()
    with session_scope(temp_db_url) as session:
        assert session.get(Opportunity, opp_ai_id).company_id == acme_id
        assert session.get(Opportunity, opp_amb_id).company_id is None
        links = list_links_for_recruiter(session, rec_id)
        assert len(links) == 2
        by_opp = {lnk.opportunity_id: lnk for lnk in links}
        # GenAI Intern matches more domain tokens than Python Backend Intern -> distinct scores!
        assert by_opp[opp_ai_id].match_score > by_opp[opp_py_id].match_score


def test_relationship_pipeline_pause_and_rollback(temp_db_url: str) -> None:
    engine = RelationshipMappingEngine()
    with session_scope(temp_db_url) as session:
        c = create_company(session, name="Pause Co", website_url="https://pause.in", domain="pause.in")
        create_recruiter(session, name="Rec", role="Technical Recruiter", company_name="Pause Co", company_id=c.id)
        session.add(
            Opportunity(
                dedup_key=compute_dedup_key("Pause Co", "AI Intern", "https://pause.in/1"),
                company_id=c.id,
                company_name="Pause Co",
                position="AI Intern",
            )
        )
        set_system_flag(session, "system_paused", "true")
        res = engine.run_mapping(session)
        assert res.paused is True
        assert res.links_created == 0
        assert list_agent_executions(session, agent_name="relationship_mapping")[0].execution_status == "skipped"

        set_system_flag(session, "system_paused", "false")

    with patch(
        "app.services.relationship_mapping.pipeline.upsert_relationship_link",
        side_effect=SQLAlchemyError("simulated db error"),
    ):
        with pytest.raises(SQLAlchemyError):
            with session_scope(temp_db_url) as session:
                engine.run_mapping(session)

    with session_scope(temp_db_url) as session:
        assert session.query(RecruiterOpportunityLink).count() == 0


def test_deleted_company_cascades_or_cleans_links_and_preserves_confirmed_links(
    temp_db_url: str,
) -> None:
    from app.database.repositories.relationship_repo import cleanup_orphaned_company_links

    with session_scope(temp_db_url) as session:
        c = create_company(session, name="Del Co", website_url="https://delco.in", domain="delco.in")
        r = create_recruiter(session, name="Rec", role="Technical Recruiter", company_name="Del Co", company_id=c.id)
        opp = Opportunity(
            dedup_key=compute_dedup_key("Del Co", "AI Intern", "https://delco.in/1"),
            company_id=c.id,
            company_name="Del Co",
            position="AI Intern",
        )
        session.add(opp)
        session.flush()

        # Confirmed link is NOT overwritten by weaker unconfirmed update
        lnk, created = upsert_relationship_link(
            session,
            recruiter_id=r.id,
            opportunity_id=opp.id,
            company_id=c.id,
            relationship_type="explicit_role_contact",
            confidence_level="high",
            match_score=96.0,
            verification_status="verified",
            is_confirmed=True,
        )
        assert created is True
        lnk2, created2 = upsert_relationship_link(
            session,
            recruiter_id=r.id,
            opportunity_id=opp.id,
            company_id=c.id,
            relationship_type="general_company_contact",
            confidence_level="low",
            match_score=40.0,
            verification_status="needs_verification",
            is_confirmed=False,
        )
        assert created2 is False
        assert lnk2.is_confirmed is True
        assert lnk2.match_score == 96.0

        # Deleting the company must not leave orphaned/misleading relationship records
        session.delete(c)
        session.flush()
        cleanup_orphaned_company_links(session)
        assert session.query(RecruiterOpportunityLink).count() == 0
