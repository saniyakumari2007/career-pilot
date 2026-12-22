"""Comprehensive repository tests for Company, Recruiter, and CompanyResearchHistory."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.database.models import Opportunity
from app.database.repositories.company_repo import (
    check_duplicate_company,
    create_company,
    get_company_by_dedup_key,
    get_company_by_domain,
    get_company_by_id,
    link_opportunity_to_company,
    list_companies,
    normalize_company_domain,
    search_companies,
    update_company,
    update_company_research_status,
    update_company_score,
)
from app.database.repositories.company_research_repo import (
    get_history_by_company,
    get_history_by_run,
    get_latest_successful_research,
    list_recent_research,
    save_research_history,
)
from app.database.repositories.recruiter_repo import (
    check_duplicate_recruiter,
    create_recruiter,
    get_recruiter_by_dedup_key,
    get_recruiter_by_id,
    get_recruiters_by_company,
    get_recruiters_by_opportunity,
    list_recruiters,
    search_recruiters,
    update_recruiter,
    update_recruiter_contact_status,
    update_recruiter_verification,
)
from app.database.session import dispose_engines, session_scope
from app.utils.security import compute_dedup_key


# ---------------------------------------------------------------------------
# Company repository tests
# ---------------------------------------------------------------------------
def test_company_crud_normalization_and_dedup(temp_db_url: str) -> None:
    assert normalize_company_domain("https://www.Sarvam.AI/careers/") == "sarvam.ai"
    assert normalize_company_domain("WWW.DRDO.GOV.IN:443/jobs") == "drdo.gov.in"

    with session_scope(temp_db_url) as session:
        c = create_company(
            session,
            name="Sarvam AI",
            website_url="https://www.sarvam.ai",
            careers_url="https://www.sarvam.ai/careers",
            organization_category="startup",
            locations=["Bengaluru", "Noida"],
            headquarters_location="Bengaluru",
            technical_domains=["Generative AI", "LLMs", "NLP"],
            internship_availability="confirmed_available",
            verification_status="verified",
            company_priority_score=88.5,
        )
        cid = c.id
        dk = c.dedup_key

    with session_scope(temp_db_url) as session:
        assert get_company_by_id(session, cid) is not None
        assert get_company_by_dedup_key(session, dk) is not None
        assert get_company_by_domain(session, "https://sarvam.ai/about") is not None
        assert get_company_by_id(session, "cmp_missing") is None

        assert check_duplicate_company(session, domain="www.sarvam.ai") is not None
        with pytest.raises(ValueError, match="Duplicate company"):
            create_company(session, name="Sarvam AI Clone", website_url="https://sarvam.ai")


def test_company_filtering_search_pagination_and_updates(temp_db_url: str) -> None:
    with session_scope(temp_db_url) as session:
        c1 = create_company(
            session,
            name="DRDO CAIR",
            website_url="https://drdo.gov.in",
            organization_category="government",
            locations=["Delhi NCR", "Bengaluru"],
            headquarters_location="New Delhi",
            ai_ml_activities="AI & Robotics defence research",
            internship_availability="confirmed_available",
            verification_status="verified",
            company_priority_score=92.0,
        )
        c2 = create_company(
            session,
            name="Noida GenAI Startup",
            website_url="https://noidagenai.example",
            organization_category="startup",
            locations=["Noida"],
            headquarters_location="Noida",
            ai_ml_activities="RAG and Agentic AI workflows",
            internship_availability="needs_verification",
            verification_status="partially_verified",
            company_priority_score=78.0,
        )
        c3 = create_company(
            session,
            name="IIT Delhi AI Lab",
            website_url="https://iitd.ac.in",
            organization_category="university",
            locations=["New Delhi"],
            headquarters_location="New Delhi",
            internship_availability="historical_openings",
            verification_status="verified",
            company_priority_score=85.0,
        )

        # Filters
        assert [c.id for c in list_companies(session, organization_category="government")] == [c1.id]
        assert len(list_companies(session, verification_status="verified")) == 2
        assert [c.id for c in list_companies(session, location="Noida")] == [c2.id]
        assert [c.id for c in list_companies(session, internship_availability="historical_openings")] == [c3.id]
        assert len(list_companies(session, min_priority_score=80.0)) == 2
        assert [c.id for c in search_companies(session, "Agentic AI")] == [c2.id]

        # Pagination
        page1 = list_companies(session, sort_by="score_desc", limit=2, offset=0)
        page2 = list_companies(session, sort_by="score_desc", limit=2, offset=2)
        assert [c.id for c in page1] == [c1.id, c3.id]
        assert [c.id for c in page2] == [c2.id]

        # Updates
        updated = update_company(session, c2.id, {"headquarters_location": "Noida, UP"})
        assert updated is not None and updated.headquarters_location == "Noida, UP"
        assert update_company(session, "cmp_none", {"headquarters_location": "X"}) is None

        scored = update_company_score(
            session,
            c2.id,
            priority_score=84.5,
            score_breakdown={"ai_ml_relevance": 25.0, "location_suitability": 10.0},
            score_explanation="Strong Agentic AI focus in Noida.",
        )
        assert scored is not None and scored.company_priority_score == 84.5
        assert scored.company_score_updated_at is not None

        res_upd = update_company_research_status(
            session, c2.id, research_status="completed", increment_version=True
        )
        assert res_upd is not None and res_upd.research_version == 2
        assert res_upd.last_researched_at is not None


def test_company_validation_and_opportunity_linking(temp_db_url: str) -> None:
    with session_scope(temp_db_url) as session:
        with pytest.raises(ValueError, match="company_priority_score"):
            create_company(session, name="Bad Score Co", company_priority_score=120.0)
        with pytest.raises(ValueError, match="organization_category"):
            create_company(session, name="Bad Cat Co", organization_category="alien_corp")
        with pytest.raises(ValueError, match="Invalid HTTP/HTTPS URL"):
            create_company(session, name="Bad URL Co", website_url="javascript:alert(1)")

        comp = create_company(session, name="Linkable Labs", website_url="https://linkable.example")
        opp = Opportunity(
            dedup_key=compute_dedup_key("Linkable Labs", "AI Intern", "https://linkable.example/intern"),
            company_name="Linkable Labs",
            position="AI Intern",
        )
        session.add(opp)
        session.flush()

        linked = link_opportunity_to_company(session, opp.id, comp.id)
        assert linked is not None and linked.company_id == comp.id
        assert link_opportunity_to_company(session, "opp_missing", comp.id) is None


# ---------------------------------------------------------------------------
# Recruiter repository tests
# ---------------------------------------------------------------------------
def test_recruiter_crud_relationships_filtering_and_validation(temp_db_url: str) -> None:
    with session_scope(temp_db_url) as session:
        comp = create_company(session, name="Alpha AI", website_url="https://alpha.example")
        opp = Opportunity(
            dedup_key=compute_dedup_key("Alpha AI", "GenAI Intern", "https://alpha.example/jobs/1"),
            company_id=comp.id,
            company_name="Alpha AI",
            position="GenAI Intern",
        )
        session.add(opp)
        session.flush()

        r1 = create_recruiter(
            session,
            name="Priya Sharma",
            role="Technical Recruiter",
            company_name="Alpha AI",
            company_id=comp.id,
            opportunity_id=opp.id,
            public_profile_url="https://alpha.example/team/priya-sharma",
            source_url="https://alpha.example/team",
            verification_status="verified",
            relevance_score=91.0,
        )
        r2 = create_recruiter(
            session,
            name="Rohan Verma",
            role="AI/ML Team Lead",
            company_name="Alpha AI",
            company_id=comp.id,
            source_url="https://alpha.example/research/rohan",
            verification_status="needs_verification",
            relevance_score=74.0,
        )

        assert get_recruiter_by_id(session, r1.id) is not None
        assert get_recruiter_by_dedup_key(session, r1.dedup_key) is not None
        assert get_recruiter_by_id(session, "rec_missing") is None
        assert len(get_recruiters_by_company(session, comp.id)) == 2
        assert [r.id for r in get_recruiters_by_opportunity(session, opp.id)] == [r1.id]

        # Duplicate check & prevention
        assert check_duplicate_recruiter(session, public_profile_url="https://alpha.example/team/priya-sharma/") is not None
        with pytest.raises(ValueError, match="Duplicate recruiter"):
            create_recruiter(
                session,
                name="Priya Sharma",
                company_name="Alpha AI",
                public_profile_url="https://alpha.example/team/priya-sharma",
            )

        # Search & filters
        assert [r.id for r in list_recruiters(session, verification_status="verified")] == [r1.id]
        assert [r.id for r in list_recruiters(session, min_relevance_score=80.0)] == [r1.id]
        assert [r.id for r in search_recruiters(session, "Team Lead")] == [r2.id]

        # Updates
        upd = update_recruiter_verification(
            session, r2.id, verification_status="partially_verified", research_notes="Confirmed team page."
        )
        assert upd is not None and upd.verification_status == "partially_verified"
        assert upd.last_researched_at is not None

        c_upd = update_recruiter_contact_status(session, r1.id, "Draft Prepared")
        assert c_upd is not None and c_upd.contact_status == "Draft Prepared"
        assert update_recruiter(session, "rec_missing", {"role": "HR"}) is None

        # Validation failures
        with pytest.raises(ValueError, match="relevance_score"):
            create_recruiter(session, name="Bad Score", relevance_score=-5.0)
        with pytest.raises(ValueError, match="company_id does not exist"):
            create_recruiter(session, name="Bad FK", company_id="cmp_nonexistent")
        with pytest.raises(ValueError, match="Invalid HTTP/HTTPS URL"):
            create_recruiter(session, name="Bad URL", source_url="ftp://bad.example")


# ---------------------------------------------------------------------------
# Company research history tests
# ---------------------------------------------------------------------------
def test_company_research_history_lifecycle_and_restart_persistence(temp_db_url: str) -> None:
    t0 = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(hours=4)
    t2 = t0 + timedelta(hours=8)

    with session_scope(temp_db_url) as session:
        comp = create_company(session, name="History Corp", website_url="https://history.example")
        h1 = save_research_history(
            session,
            company_id=comp.id,
            research_run_id="run_001",
            research_type="initial_profile",
            research_status="completed",
            source_urls=["https://history.example/about"],
            findings_summary="Found AI engineering team.",
            verification_status="verified",
            researched_at=t0,
            metadata={"queries": 1},
        )
        h2 = save_research_history(
            session,
            company_id=comp.id,
            research_run_id="run_002",
            research_type="internship_check",
            research_status="completed",
            source_urls=["https://history.example/careers"],
            findings_summary="Confirmed summer internship page.",
            verification_status="verified",
            researched_at=t1,
        )
        h3 = save_research_history(
            session,
            company_id=comp.id,
            research_run_id="run_003",
            research_type="refresh",
            research_status="failed",
            findings_summary="Transient timeout.",
            verification_status="needs_verification",
            researched_at=t2,
        )

        # Validation checks
        with pytest.raises(ValueError, match="company_id does not exist"):
            save_research_history(session, company_id="cmp_missing", findings_summary="bad")
        with pytest.raises(ValueError, match="Invalid research_status"):
            save_research_history(session, company_id=comp.id, research_status="unknown_state")

        comp_id = comp.id
        h1_id, h2_id, h3_id = h1.id, h2.id, h3.id

    dispose_engines()
    with session_scope(temp_db_url) as session:
        all_hist = get_history_by_company(session, comp_id)
        assert [h.id for h in all_hist] == [h3_id, h2_id, h1_id]

        # Pagination
        p1 = get_history_by_company(session, comp_id, limit=2, offset=0)
        p2 = get_history_by_company(session, comp_id, limit=2, offset=2)
        assert len(p1) == 2 and len(p2) == 1

        # Latest successful skips failed `h3`
        latest_ok = get_latest_successful_research(session, comp_id)
        assert latest_ok is not None and latest_ok.id == h2_id

        by_run = get_history_by_run(session, "run_002")
        assert [h.id for h in by_run] == [h2_id]

        recent_failed = list_recent_research(session, research_status="failed")
        assert [h.id for h in recent_failed] == [h3_id]
