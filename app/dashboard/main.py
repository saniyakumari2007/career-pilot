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
from app.utils.auth import verify_password  # noqa: E402


def _bootstrap() -> None:
    """Idempotently verify schema and seed default profile on first page run."""
    cfg = get_settings()
    init_db(cfg)


def _check_dashboard_auth() -> bool:
    """Enforce password login when DASHBOARD_AUTH_ENABLED=true."""
    cfg = get_settings()
    if not cfg.dashboard_auth_enabled:
        return True
    if st.session_state.get("cp_authenticated") is True:
        return True

    st.title("CAREER PILOT — Sign In")
    st.caption("Private deployment authentication is enabled.")
    if not cfg.dashboard_password_hash:
        st.error("DASHBOARD_AUTH_ENABLED is true, but DASHBOARD_PASSWORD_HASH is not configured.")
        return False

    with st.form("cp_login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign In", type="primary")
        if submitted:
            if username.strip() == cfg.dashboard_username and verify_password(password, cfg.dashboard_password_hash):
                st.session_state["cp_authenticated"] = True
                st.rerun()
            else:
                st.error("Invalid username or password.")
    return False


def main() -> None:
    st.set_page_config(
        page_title="CAREER PILOT",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _bootstrap()
    inject_theme()
    if not _check_dashboard_auth():
        return

    with session_scope() as session:
        paused = get_system_flag(session, "system_paused", "false").lower() == "true"

    with st.sidebar:
        st.markdown('<div class="cp-sidebar-brand">CAREER PILOT</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="cp-sidebar-meta">Autonomous Career System · Production Ready (M10)</div>',
            unsafe_allow_html=True,
        )
        pill_class = "cp-badge-paused" if paused else "cp-badge-active"
        pill_label = "Paused" if paused else "Ready"
        st.markdown(
            f'<span class="cp-badge {pill_class}">{pill_label}</span>',
            unsafe_allow_html=True,
        )
        st.divider()
        if get_settings().dashboard_auth_enabled and st.session_state.get("cp_authenticated"):
            if st.button("Sign Out", key="cp_logout_btn"):
                st.session_state["cp_authenticated"] = False
                st.rerun()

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
