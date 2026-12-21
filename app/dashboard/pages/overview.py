"""Overview Dashboard — live KPIs, system control, agent registry, and recent activity."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.agents.registry import AGENT_REGISTRY
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.repositories.activity_repo import (
    list_agent_executions,
    set_system_flag,
)
from app.database.repositories.overview_repo import get_dashboard_metrics
from app.database.repositories.profile_repo import get_profile
from app.database.session import session_scope
from app.logging_system.activity_logger import ActivityLogger


def render() -> None:
    with session_scope() as session:
        profile = get_profile(session)
        metrics = get_dashboard_metrics(session)
        recent_execs = list_agent_executions(session, limit=8)

    paused = bool(metrics["system_paused"])
    badge_text = "System Paused" if paused else "Operational (Manual / M1)"
    badge_kind = "paused" if paused else "active"

    render_header(
        title="Overview Dashboard",
        subtitle=(
            f"Target: {profile.target_window} · {profile.preferred_duration} · "
            f"{', '.join(profile.location_priorities[:3])}"
        ),
        badge_text=badge_text,
        badge_kind=badge_kind,
    )

    # Top KPI row 1
    row1 = st.columns(4)
    with row1[0]:
        render_kpi_card("Total Opportunities", metrics["total_opportunities"], "Tracked in database")
    with row1[1]:
        render_kpi_card("Relevant Opportunities", metrics["relevant_opportunities"], "Score >= 60")
    with row1[2]:
        render_kpi_card("Applications Submitted", metrics["applications_submitted"], f"{metrics['applications_total']} total tracked")
    with row1[3]:
        render_kpi_card("Interviews Received", metrics["interviews_received"], "Active or selected")

    st.write("")

    # Top KPI row 2
    row2 = st.columns(4)
    with row2[0]:
        render_kpi_card("Pending Approvals", metrics["pending_approvals"], "Awaiting your decision")
    with row2[1]:
        render_kpi_card("Recruiters Researched", metrics["recruiters_researched"], f"{metrics['companies_researched']} companies stored")
    with row2[2]:
        render_kpi_card("Email Drafts", metrics["email_drafts"], f"{metrics['linkedin_drafts']} LinkedIn drafts")
    with row2[3]:
        render_kpi_card("Agent Executions", metrics["agent_executions"], f"{metrics['errors_unresolved']} unresolved errors")

    st.divider()

    # Quick operational controls + profile snapshot
    left, right = st.columns([1.2, 1.8])
    with left:
        st.subheader("System Control")
        st.caption(
            "External communications and applications always require explicit approval. "
            "Use this control to pause or resume background automation."
        )
        btn_label = "Resume System" if paused else "Pause System"
        if st.button(btn_label, type="primary" if paused else "secondary", use_container_width=True):
            new_val = "false" if paused else "true"
            action_desc = "Resumed autonomous execution flag" if paused else "Paused autonomous execution flag"
            with session_scope() as session:
                set_system_flag(session, "system_paused", new_val)
                ActivityLogger().log_action(
                    session,
                    agent_name="system",
                    task_description=action_desc,
                    execution_status="success",
                    output_summary=f"system_paused={new_val}",
                )
            st.rerun()

        st.markdown("**Active Profile Snapshot**")
        st.write(f"- **Student:** {profile.full_name} ({profile.university})")
        st.write(f"- **Academic Year:** {profile.academic_year}")
        cgpa_str = f"{profile.cgpa:.1f}" if profile.cgpa is not None else "Not set"
        st.write(f"- **CGPA:** {cgpa_str} ({profile.cgpa_note})")
        st.write(f"- **Flagship Project:** {profile.flagship_project}")

    with right:
        st.subheader("Recent Activity")
        if not recent_execs:
            st.info(
                "No agent activity has been recorded yet. Use Settings or CLI (`python main.py init-db`) "
                "to log system actions. All figures above reflect live database records."
            )
        else:
            df = pd.DataFrame(
                [
                    {
                        "Time (UTC)": e.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                        "Agent": e.agent_name,
                        "Task": e.task_description,
                        "Status": e.execution_status,
                        "Summary": e.output_summary,
                    }
                    for e in recent_execs
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Multi-Agent Architecture Status")
    st.caption("All 10 specialized agents and the LangGraph Career Manager supervisor.")
    agent_df = pd.DataFrame(
        [
            {
                "Agent": a.name,
                "Milestone": a.milestone,
                "Status": a.status,
                "Approval Gate": "Required" if a.requires_approval else "Read/Prep Only",
                "Responsibility": a.responsibility,
            }
            for a in AGENT_REGISTRY
        ]
    )
    st.dataframe(agent_df, use_container_width=True, hide_index=True)
