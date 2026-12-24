"""Smoke tests ensuring every Streamlit page renders without runtime exceptions."""

from __future__ import annotations

import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_overview_renders_cleanly() -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    at = AppTest.from_file(str(PROJECT_ROOT / "app" / "dashboard" / "main.py"), default_timeout=15)
    at.run()
    assert not at.exception, f"Dashboard raised exception: {at.exception}"


def test_opportunities_page_renders_cleanly() -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    def _run_page() -> None:
        from app.dashboard.pages.opportunities import render
        from app.database.session import init_db

        init_db()
        render()

    at = AppTest.from_function(_run_page, default_timeout=15)
    at.run()
    assert not at.exception, f"Opportunities page raised exception: {at.exception}"


def test_companies_and_recruiters_pages_render_empty_and_populated(
    tmp_path: Path, monkeypatch
) -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    db_file = tmp_path / "dash_m3.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.config.settings import get_settings
    from app.database.models import Opportunity
    from app.database.session import dispose_engines, init_db, session_scope
    from app.services.company_intelligence.pipeline import CompanyIntelligenceEngine
    from app.services.company_scoring.pipeline import CompanyScoringPipeline
    from app.services.recruiter_research.pipeline import RecruiterResearchEngine
    from app.services.relationship_mapping.pipeline import RelationshipMappingEngine
    from app.utils.security import compute_dedup_key

    get_settings.cache_clear()
    init_db(database_url=db_url)

    def _render_companies() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.companies import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    def _render_recruiters() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.recruiters import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    try:
        # Empty state renders cleanly
        at_c_empty = AppTest.from_function(_render_companies, default_timeout=15)
        at_c_empty.run()
        assert not at_c_empty.exception, f"Companies page (empty) raised: {at_c_empty.exception}"

        at_r_empty = AppTest.from_function(_render_recruiters, default_timeout=15)
        at_r_empty.run()
        assert not at_r_empty.exception, f"Recruiters page (empty) raised: {at_r_empty.exception}"

        # Seed realistic mock records and verify populated rendering
        with session_scope(db_url) as session:
            c_res = CompanyIntelligenceEngine().research_companies(session, mode="mock")
            CompanyScoringPipeline().score_companies(session, c_res.company_ids)
            session.add(
                Opportunity(
                    dedup_key=compute_dedup_key("Noida GenAI Labs (MOCK)", "GenAI Intern", "https://noida-genai.example.test/1"),
                    company_id=c_res.company_ids[1],
                    company_name="Noida GenAI Labs (MOCK)",
                    position="GenAI Intern",
                    required_skills=["Python", "RAG", "Generative AI"],
                    relevance_score=90.0,
                )
            )
            session.flush()
            RecruiterResearchEngine().research_for_companies(session, c_res.company_ids, mode="mock")
            RelationshipMappingEngine().run_mapping(session, c_res.company_ids)

        at_c_pop = AppTest.from_function(_render_companies, default_timeout=15)
        at_c_pop.run()
        assert not at_c_pop.exception, f"Companies page (populated) raised: {at_c_pop.exception}"

        at_r_pop = AppTest.from_function(_render_recruiters, default_timeout=15)
        at_r_pop.run()
        assert not at_r_pop.exception, f"Recruiters page (populated) raised: {at_r_pop.exception}"
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_email_drafts_page_renders_empty_and_populated(
    tmp_path: Path, monkeypatch
) -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    db_file = tmp_path / "dash_m4.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.config.settings import get_settings
    from app.database.session import dispose_engines, init_db, session_scope
    from app.services.email_outreach.pipeline import EmailOutreachEngine

    get_settings.cache_clear()
    init_db(database_url=db_url)

    def _render_email_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.email_drafts import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    try:
        at_empty = AppTest.from_function(_render_email_page, default_timeout=15)
        at_empty.run()
        assert not at_empty.exception, f"Email page (empty) raised: {at_empty.exception}"

        with session_scope(db_url) as session:
            EmailOutreachEngine().generate_and_save_draft(
                session,
                email_type="internship_inquiry",
                explicit_recipient="hr@example.test",
            )

        at_pop = AppTest.from_function(_render_email_page, default_timeout=15)
        at_pop.run()
        assert not at_pop.exception, f"Email page (populated) raised: {at_pop.exception}"
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_linkedin_networking_page_renders_empty_and_populated(
    tmp_path: Path, monkeypatch
) -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    db_file = tmp_path / "dash_m5.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.config.settings import get_settings
    from app.database.repositories.company_repo import create_company
    from app.database.repositories.recruiter_repo import list_recruiters
    from app.database.session import dispose_engines, init_db, session_scope
    from app.services.linkedin_networking.pipeline import (
        generate_and_save_networking_message,
        run_linkedin_discovery_pipeline,
    )
    from app.services.linkedin_networking.schemas import LinkedInMessageRequest

    get_settings.cache_clear()
    init_db(database_url=db_url)

    def _render_linkedin_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.linkedin_networking import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    try:
        at_empty = AppTest.from_function(_render_linkedin_page, default_timeout=15)
        at_empty.run()
        assert not at_empty.exception, f"LinkedIn page (empty) raised: {at_empty.exception}"

        with session_scope(db_url) as session:
            comp = create_company(session, name="Example Robotics", ai_ml_activities="Agentic AI")
            run_linkedin_discovery_pipeline(session, company_id=comp.id, mode="mock")
            rec = list_recruiters(session, company_id=comp.id)[0]
            generate_and_save_networking_message(
                session,
                LinkedInMessageRequest(
                    recruiter_id=rec.id,
                    company_id=comp.id,
                    message_type="connection_request",
                    use_llm=False,
                ),
                mock_mode=True,
            )

        at_pop = AppTest.from_function(_render_linkedin_page, default_timeout=15)
        at_pop.run()
        assert not at_pop.exception, f"LinkedIn page (populated) raised: {at_pop.exception}"
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_applications_page_renders_empty_and_populated(
    tmp_path: Path, monkeypatch
) -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    db_file = tmp_path / "dash_m6.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.config.settings import get_settings
    from app.database.session import dispose_engines, init_db, session_scope
    from app.services.application_assistant.pipeline import ApplicationAssistantEngine

    get_settings.cache_clear()
    init_db(database_url=db_url)

    def _render_apps_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.applications import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    try:
        at_empty = AppTest.from_function(_render_apps_page, default_timeout=15)
        at_empty.run()
        assert not at_empty.exception, f"Applications page (empty) raised: {at_empty.exception}"

        with session_scope(db_url) as session:
            ApplicationAssistantEngine().prepare_manual_application(
                session,
                company_name="Example AI",
                position="GenAI Intern",
                official_form_url="https://example.test/apply",
                description="2-month Python LLM RAG internship in Noida for May-June 2027.",
                is_mock=True,
            )

        at_pop = AppTest.from_function(_render_apps_page, default_timeout=15)
        at_pop.run()
        assert not at_pop.exception, f"Applications page (populated) raised: {at_pop.exception}"
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_resume_and_skill_gap_pages_render_empty_and_populated(
    tmp_path: Path, monkeypatch
) -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    db_file = tmp_path / "dash_m7.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.config.settings import get_settings
    from app.database.repositories.resume_repo import create_resume_version
    from app.database.session import dispose_engines, init_db, session_scope
    from app.services.resume_intelligence.pipeline import ResumeIntelligenceEngine
    from app.services.skill_gap.analyzer import SkillGapEngine

    get_settings.cache_clear()
    init_db(database_url=db_url)

    def _render_resume_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.resume_intelligence import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    def _render_skill_gap_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.skill_gap import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    try:
        for fn, name in ((_render_resume_page, "Resume"), (_render_skill_gap_page, "SkillGap")):
            at_e = AppTest.from_function(fn, default_timeout=15)
            at_e.run()
            assert not at_e.exception, f"{name} page (empty) raised: {at_e.exception}"

        with session_scope(db_url) as session:
            row = create_resume_version(
                session,
                version_label="v1-smoke",
                extracted_text="Education\nB.Tech CSE VIT-AP\nSkills\nPython, RAG\nProjects\nBuilt GENESIS RAG system.",
                extracted_skills=["Python", "RAG"],
                extracted_projects=["Built GENESIS RAG system."],
                parse_status="manual",
                set_active=True,
            )
            ResumeIntelligenceEngine().run_analysis(session, row.id)
            SkillGapEngine().run_analysis(session, persist=True)

        for fn, name in ((_render_resume_page, "Resume"), (_render_skill_gap_page, "SkillGap")):
            at_p = AppTest.from_function(fn, default_timeout=15)
            at_p.run()
            assert not at_p.exception, f"{name} page (populated) raised: {at_p.exception}"
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_interview_and_market_pages_render_empty_and_populated(
    tmp_path: Path, monkeypatch
) -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    db_file = tmp_path / "dash_m8.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.config.settings import get_settings
    from app.database.models import Opportunity
    from app.database.session import dispose_engines, init_db, session_scope
    from app.services.interview_prep.pipeline import InterviewPrepEngine
    from app.services.market_intelligence.analyzer import MarketIntelligenceEngine
    from app.utils.security import compute_dedup_key

    get_settings.cache_clear()
    init_db(database_url=db_url)

    def _render_iv_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.interview_prep import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    def _render_mkt_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.market_intelligence import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    try:
        for fn, name in ((_render_iv_page, "Interview"), (_render_mkt_page, "Market")):
            at_e = AppTest.from_function(fn, default_timeout=15)
            at_e.run()
            assert not at_e.exception, f"{name} page (empty) raised: {at_e.exception}"

        with session_scope(db_url) as session:
            opp = Opportunity(
                dedup_key=compute_dedup_key("opp", "smoke", "ai"),
                company_name="Smoke AI",
                position="GenAI Intern",
                description="Python, RAG, LLM",
                official_apply_url="https://example.test/smoke",
                source_url="https://example.test/smoke",
            )
            session.add(opp)
            session.flush()
            InterviewPrepEngine().start_mock_session(session, opportunity_id=opp.id)
            MarketIntelligenceEngine().generate_market_report(session, report_type="weekly")

        for fn, name in ((_render_iv_page, "Interview"), (_render_mkt_page, "Market")):
            at_p = AppTest.from_function(fn, default_timeout=15)
            at_p.run()
            assert not at_p.exception, f"{name} page (populated) raised: {at_p.exception}"
    finally:
        dispose_engines()
        get_settings.cache_clear()


def test_career_manager_page_renders_empty_and_populated(
    tmp_path: Path, monkeypatch
) -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    db_file = tmp_path / "dash_m9.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.agents.langgraph_manager import CareerManagerGraph
    from app.config.settings import get_settings
    from app.database.session import dispose_engines, init_db, session_scope

    get_settings.cache_clear()
    init_db(database_url=db_url)

    def _render_cm_page() -> None:
        from app.config.settings import get_settings
        from app.dashboard.pages.career_manager import render
        from app.database.session import init_db

        get_settings.cache_clear()
        init_db()
        render()

    try:
        at_e = AppTest.from_function(_render_cm_page, default_timeout=15)
        at_e.run()
        assert not at_e.exception, f"Career Manager page (empty) raised: {at_e.exception}"

        with session_scope(db_url) as session:
            CareerManagerGraph(session).run_workflow(workflow_type="monthly", mode="mock")

        at_p = AppTest.from_function(_render_cm_page, default_timeout=15)
        at_p.run()
        assert not at_p.exception, f"Career Manager page (populated) raised: {at_p.exception}"
    finally:
        dispose_engines()
        get_settings.cache_clear()
