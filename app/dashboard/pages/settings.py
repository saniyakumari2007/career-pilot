"""Settings — editable User Profile, Pause/Resume control, and safe config snapshot."""

from __future__ import annotations

import streamlit as st

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header
from app.database.repositories.activity_repo import get_system_flag, set_system_flag
from app.database.repositories.profile_repo import get_profile, update_profile
from app.database.session import session_scope
from app.logging_system.activity_logger import ActivityLogger
from app.services.backup_service import create_verified_backup, list_backups
from app.services.health_service import collect_system_health


def _parse_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def render() -> None:
    settings = get_settings()
    with session_scope() as session:
        profile = get_profile(session)
        paused = get_system_flag(session, "system_paused", "false").lower() == "true"

    render_header(
        title="Settings & User Profile",
        subtitle="Update your academic profile, internship preferences, safety controls, and view masked environment config.",
        badge_text="Paused" if paused else "Active",
        badge_kind="paused" if paused else "active",
    )

    tab_profile, tab_safety, tab_config, tab_health = st.tabs(
        ["User Profile & Preferences", "Safety & Pause Control", "Environment & Integrations", "Backups & System Health"]
    )

    with tab_profile:
        with st.form("user_profile_form"):
            c1, c2 = st.columns(2)
            with c1:
                full_name = st.text_input("Full Name", value=profile.full_name)
                degree = st.text_input("Degree", value=profile.degree)
                university = st.text_input("University", value=profile.university)
                academic_year = st.text_input("Academic Year", value=profile.academic_year)
                cgpa = st.number_input(
                    "CGPA",
                    min_value=0.0,
                    max_value=10.0,
                    value=float(profile.cgpa if profile.cgpa is not None else 0.0),
                    step=0.01,
                )
                cgpa_note = st.text_input("CGPA Note", value=profile.cgpa_note)
            with c2:
                github_url = st.text_input("GitHub URL", value=profile.github_url)
                linkedin_url = st.text_input("LinkedIn URL (optional)", value=profile.linkedin_url)
                email = st.text_input("Contact Email (optional)", value=profile.email)
                target_window = st.text_input("Target Internship Window", value=profile.target_window)
                preferred_duration = st.text_input("Preferred Duration", value=profile.preferred_duration)
                paid_preferred = st.checkbox("Prefer paid opportunities", value=bool(profile.paid_preferred))

            flagship_project = st.text_area("Flagship Project", value=profile.flagship_project, height=80)
            interests_text = st.text_area(
                "Primary Technical Interests (one per line)",
                value="\n".join(profile.primary_interests or []),
                height=140,
            )
            leadership_text = st.text_area(
                "Leadership Roles (one per line)",
                value="\n".join(profile.leadership_roles or []),
                height=80,
            )
            locations_text = st.text_area(
                "Location Priorities (in priority order, one per line)",
                value="\n".join(profile.location_priorities or []),
                height=100,
            )
            opp_types_text = st.text_area(
                "Preferred Opportunity Types (one per line)",
                value="\n".join(profile.preferred_opportunity_types or []),
                height=150,
            )
            notes = st.text_area("Verification & Policy Notes", value=profile.notes, height=80)

            submitted = st.form_submit_button("Save Profile Changes", type="primary")
            if submitted:
                updates = {
                    "full_name": full_name.strip(),
                    "degree": degree.strip(),
                    "university": university.strip(),
                    "academic_year": academic_year.strip(),
                    "cgpa": float(cgpa),
                    "cgpa_note": cgpa_note.strip(),
                    "github_url": github_url.strip(),
                    "linkedin_url": linkedin_url.strip(),
                    "email": email.strip(),
                    "target_window": target_window.strip(),
                    "preferred_duration": preferred_duration.strip(),
                    "paid_preferred": paid_preferred,
                    "flagship_project": flagship_project.strip(),
                    "primary_interests": _parse_lines(interests_text),
                    "leadership_roles": _parse_lines(leadership_text),
                    "location_priorities": _parse_lines(locations_text),
                    "preferred_opportunity_types": _parse_lines(opp_types_text),
                    "notes": notes.strip(),
                }
                with session_scope() as session:
                    update_profile(session, updates)
                    ActivityLogger().log_action(
                        session,
                        agent_name="system",
                        task_description="Updated user profile via Settings dashboard",
                        execution_status="success",
                        output_summary=f"Target={updates['target_window']}, Duration={updates['preferred_duration']}",
                    )
                st.success("Profile saved to database and will persist across restarts.")

    with tab_safety:
        st.subheader("Global Pause / Stop Mechanism")
        st.write(
            "When paused, scheduled background tasks and autonomous agent actions will not execute."
        )
        new_state = st.toggle("Pause autonomous system execution", value=paused)
        if new_state != paused:
            val_str = "true" if new_state else "false"
            with session_scope() as session:
                set_system_flag(session, "system_paused", val_str)
                ActivityLogger().log_action(
                    session,
                    agent_name="system",
                    task_description=f"Set system_paused={val_str} via Settings",
                    output_summary="Persisted in system_state table",
                )
            st.rerun()

        st.divider()
        st.subheader("Human-in-the-Loop Safeguards")
        st.write(f"- Outbound actions enabled: **{settings.outbound_actions_enabled}**")
        st.write(f"- Approval required for email: **{settings.require_approval_for_email}**")
        st.write(f"- Approval required for LinkedIn drafts: **{settings.require_approval_for_linkedin}**")
        st.write(f"- Approval required for applications: **{settings.require_approval_for_applications}**")
        st.write(f"- Approval required for resume modifications: **{settings.require_approval_for_resume_edits}**")

    with tab_config:
        st.subheader("Configuration Snapshot (Secrets Masked)")
        st.caption("Edit API keys inside `.env` (never committed to Git). Raw credentials are never displayed.")
        st.json(settings.safe_summary())

    with tab_health:
        st.subheader("System Health, Quotas & Database Backups")
        with session_scope() as session:
            health = collect_system_health(session, settings=settings)

        for note in health["notifications"]:
            lvl = note["level"]
            if lvl == "error":
                st.error(note["message"])
            elif lvl == "warning":
                st.warning(note["message"])
            else:
                st.info(note["message"])

        st.json(
            {
                "database_ok": health["database_ok"],
                "database_backend": health["database_backend"],
                "scheduler_running": health["scheduler_running"],
                "credentials": health["credentials"],
                "quotas": health["quotas"],
                "backup_count": health["backup_count"],
                "latest_backup": health["latest_backup"],
            }
        )

        if settings.is_sqlite:
            if st.button("Create Verified SQLite Backup", key="set_create_bk"):
                try:
                    res = create_verified_backup(settings=settings, label="manual")
                    st.success(f"Backup created & verified: {res['backup_path']} ({res['size_bytes']} bytes)")
                except Exception as exc:
                    st.error(f"Backup failed: {exc}")
            backups = list_backups(settings=settings)
            if backups:
                st.write("**Existing Verified Backups (gitignored `data/backups/`)**")
                for bk in backups:
                    st.write(f"- `{bk.name}` ({bk.stat().st_size} bytes)")
