"""Unit tests for Milestone 5 LinkedIn Networking scoring, message generation, and repository."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

from app.config.settings import Settings
from app.database.migrations import ensure_m5_columns
from app.database.models import Company, Opportunity, Recruiter, UserProfile
from app.database.repositories.company_repo import create_company
from app.database.repositories.networking_repo import (
    approve_networking_record,
    create_networking_record,
    list_follow_up_candidates,
    mark_connected,
    mark_manually_sent,
    mark_replied,
)
from app.database.repositories.recruiter_repo import create_recruiter
from app.database.session import dispose_engines, init_db, session_scope
from app.services.linkedin_networking.message_generator import LinkedInMessageGenerator
from app.services.linkedin_networking.relevance import score_networking_relevance
from app.utils.security import compute_dedup_key, is_safe_http_url


def _setup_db(tmp_path: Path, name: str) -> str:
    db_path = tmp_path / name
    url = f"sqlite:///{db_path.as_posix()}"
    init_db(database_url=url)
    return url


def test_m5_migration_idempotency(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m5_mig.db")
    engine = create_engine(url)
    try:
        res1 = ensure_m5_columns(engine)
        res2 = ensure_m5_columns(engine)
        res3 = ensure_m5_columns(engine)
        assert res1["added_columns"] == []
        assert res2["added_columns"] == []
        assert res3["added_columns"] == []
        cols = {c["name"] for c in inspect(engine).get_columns("networking_history")}
        for expected in (
            "dedup_key",
            "company_id",
            "parent_networking_id",
            "public_profile_url",
            "follow_up_eligible",
            "follow_up_due_at",
            "manually_sent_at",
            "reply_received_at",
            "evidence_sources",
            "is_mock",
        ):
            assert expected in cols
    finally:
        engine.dispose()
        dispose_engines()


def test_invalid_profile_urls_rejected() -> None:
    assert is_safe_http_url("https://www.linkedin.com/in/example-user") is True
    assert is_safe_http_url("javascript:alert(1)") is False
    assert is_safe_http_url("ftp://example.test/profile") is False
    assert is_safe_http_url("not-a-url") is False


def test_relevance_scoring_does_not_reward_seniority_alone() -> None:
    now = datetime.now(timezone.utc)
    company = Company(
        name="Example AI Labs",
        organization_category="research_lab",
        ai_ml_activities="Generative AI, LLMs, and RAG research",
        research_activities="Agentic AI safety",
    )
    recruiter_match = Recruiter(
        name="Priya Sharma",
        role="University Technical Recruiter - AI/ML Internships",
        company_name="Example AI Labs",
        public_profile_url="https://example.test/team/priya",
        source_url="https://example.test/team/priya",
        verification_status="verified",
        last_researched_at=now,
    )
    senior_non_hiring = Recruiter(
        name="Vikram Rao",
        role="VP of Finance",
        company_name="Example AI Labs",
        verification_status="unverified",
        last_researched_at=now - timedelta(days=90),
    )

    rel_good = score_networking_relevance(recruiter_match, company=company, as_of=now)
    rel_senior = score_networking_relevance(senior_non_hiring, company=company, as_of=now)

    assert rel_good.score > rel_senior.score
    assert rel_good.confidence == "High"
    assert rel_good.is_hiring_authority_confirmed is True
    assert rel_senior.confidence == "Low"
    assert rel_senior.is_hiring_authority_confirmed is False
    assert any("Senior title alone" in m for m in rel_senior.missing_evidence)


def test_message_generator_length_and_missing_profile() -> None:
    settings = Settings(linkedin_connection_note_max_chars=300, linkedin_message_max_chars=1200)
    gen = LinkedInMessageGenerator(settings=settings)
    recruiter = Recruiter(
        name="Ananya Verma",
        role="",
        company_name="MockTech",
        verification_status="needs_verification",
    )
    company = Company(name="MockTech", ai_ml_activities="Agentic AI workflows")
    opp = Opportunity(
        dedup_key=compute_dedup_key("opp", "mocktech", "ai-intern"),
        company_name="MockTech",
        position="GenAI Intern",
        official_apply_url="https://example.test/jobs/1",
        source_url="https://example.test/jobs/1",
    )

    for mtype in (
        "connection_request",
        "recruiter_networking",
        "technical_networking",
        "research_networking",
        "follow_up",
    ):
        msg = gen.generate(
            message_type=mtype,
            recruiter=recruiter,
            company=company,
            opportunity=opp,
            profile=None,
            use_llm=False,
        )
        assert msg.char_count == len(msg.content)
        assert msg.char_count <= msg.max_chars
        assert "Ananya" in msg.content
        assert any("unspecified" in m.lower() for m in msg.missing_evidence)
        assert any("needs_verification" in w for w in msg.warnings)

    # Connection request must strictly stay <= 300 chars even with long custom focus
    long_conn = gen.generate(
        message_type="connection_request",
        recruiter=recruiter,
        company=company,
        opportunity=opp,
        profile=UserProfile(university="VIT-AP University", flagship_project="GENESIS"),
        custom_focus="extra " * 80,
        use_llm=False,
    )
    assert len(long_conn.content) <= 300


def test_cross_company_rejection_and_manual_send_lifecycle(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m5_repo.db")
    try:
        with session_scope(url) as session:
            comp_a = create_company(session, name="Alpha AI")
            comp_b = create_company(session, name="Beta Labs")
            rec_a = create_recruiter(
                session,
                dedup_key=compute_dedup_key("rec", "alpha", "alice"),
                company_id=comp_a.id,
                name="Alice",
                role="Technical Recruiter",
                company_name="Alpha AI",
            )
            opp_b = Opportunity(
                dedup_key=compute_dedup_key("opp", "beta", "intern"),
                company_id=comp_b.id,
                company_name="Beta Labs",
                position="ML Intern",
                official_apply_url="https://beta.example.test/ml",
                source_url="https://beta.example.test/ml",
            )
            session.add(opp_b)
            session.flush()

            with pytest.raises(ValueError, match="different company"):
                create_networking_record(
                    session,
                    recruiter_id=rec_a.id,
                    company_id=comp_b.id,
                    message_type="connection_request",
                    draft_content="Hello",
                )

            with pytest.raises(ValueError, match="different company"):
                create_networking_record(
                    session,
                    recruiter_id=rec_a.id,
                    opportunity_id=opp_b.id,
                    message_type="connection_request",
                    draft_content="Hello",
                )

            # Valid record & duplicate prevention
            r1 = create_networking_record(
                session,
                recruiter_id=rec_a.id,
                company_id=comp_a.id,
                message_type="connection_request",
                draft_content="Hi Alice, interested in Alpha AI.",
            )
            r2 = create_networking_record(
                session,
                recruiter_id=rec_a.id,
                company_id=comp_a.id,
                message_type="connection_request",
                draft_content="Duplicate should return existing",
            )
            assert r1.id == r2.id
            assert r1.status == "Ready for Review"
            assert r1.manually_sent_at is None

            approve_networking_record(session, r1.id)
            assert r1.approval_status == "approved"

            past_sent = datetime.now(timezone.utc) - timedelta(days=10)
            mark_manually_sent(session, r1.id, sent_at=past_sent, followup_interval_days=7)
            assert r1.status == "Manually Sent"
            assert r1.follow_up_eligible is True
            assert len(list_follow_up_candidates(session)) == 1

            mark_connected(session, r1.id)
            assert r1.status == "Connected"

            mark_replied(session, r1.id)
            assert r1.status == "Replied"
            assert r1.follow_up_eligible is False
            assert list_follow_up_candidates(session) == []
    finally:
        dispose_engines()
