"""Streamlit application entry point using multipage `st.navigation`."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is importable when invoked via `streamlit run app/dashboard/main.py`
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st  # noqa: E402

from app.config.settings import get_settings  # noqa: E402
from app.dashboard.pages import (  # noqa: E402
    activity_history,
    applications,
    career_manager,
    companies,
    email_drafts,
    interview_prep,
    linkedin_networking,
    market_intelligence,
    opportunities,
    overview,
    recruiters,
    reports,
    resume_intelligence,
    settings,
    skill_gap,
)
from app.dashboard.theme import inject_theme  # noqa: E402
from app.database.repositories.activity_repo import get_system_flag  # noqa: E402
from app.database.session import init_db, session_scope  # noqa: E402


def _bootstrap() -> None:
    """Idempotently verify schema and seed default profile on first page run."""
    cfg = get_settings()
    init_db(cfg)


def main() -> None:
    st.set_page_config(
        page_title="CAREER PILOT",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _bootstrap()
    inject_theme()

    with session_scope() as session:
        paused = get_system_flag(session, "system_paused", "false").lower() == "true"

    with st.sidebar:
        st.markdown('<div class="cp-sidebar-brand">CAREER PILOT</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="cp-sidebar-meta">Autonomous Career System · Milestone 9</div>',
            unsafe_allow_html=True,
        )
        pill_class = "cp-badge-paused" if paused else "cp-badge-active"
        pill_label = "Paused" if paused else "Ready"
        st.markdown(
            f'<span class="cp-badge {pill_class}">{pill_label}</span>',
            unsafe_allow_html=True,
        )
        st.divider()

    nav = st.navigation(
        {
            "Workspace": [
                st.Page(overview.render, title="Overview Dashboard", url_path="overview", default=True),
                st.Page(career_manager.render, title="Career Manager", url_path="career-manager"),
                st.Page(opportunities.render, title="Internship Opportunities", url_path="opportunities"),
                st.Page(companies.render, title="Company Intelligence", url_path="companies"),
                st.Page(recruiters.render, title="Recruiter Database", url_path="recruiters"),
            ],
            "Outreach & Applications": [
                st.Page(email_drafts.render, title="Email Drafts", url_path="email-drafts"),
                st.Page(linkedin_networking.render, title="LinkedIn Networking", url_path="linkedin"),
                st.Page(applications.render, title="Application Tracker", url_path="applications"),
            ],
            "Career Growth": [
                st.Page(resume_intelligence.render, title="Resume Intelligence", url_path="resume"),
                st.Page(skill_gap.render, title="Skill Gap Analysis", url_path="skill-gap"),
                st.Page(interview_prep.render, title="Interview Preparation", url_path="interviews"),
                st.Page(market_intelligence.render, title="Market Intelligence", url_path="market-intelligence"),
            ],
            "System": [
                st.Page(activity_history.render, title="Activity History", url_path="activity"),
                st.Page(reports.render, title="Reports", url_path="reports"),
                st.Page(settings.render, title="Settings", url_path="settings"),
            ],
        }
    )
    nav.run()


if __name__ == "__main__":
    main()
