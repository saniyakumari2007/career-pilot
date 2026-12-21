"""Activity History — searchable audit log, errors, and human-in-the-loop approval queue."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.dashboard.components.ui import render_header
from app.database.repositories.activity_repo import (
    decide_approval_request,
    list_agent_executions,
    list_approval_requests,
    list_distinct_agents,
    list_errors,
)
from app.database.session import session_scope
from app.logging_system.activity_logger import ActivityLogger


def render() -> None:
    render_header(
        title="Activity History & Approvals",
        subtitle="Immutable audit trail of agent executions, errors, and pending approval requests.",
        badge_text="Live DB Audit",
        badge_kind="active",
    )

    tab_exec, tab_approvals, tab_errors = st.tabs(
        ["Agent Executions", "Approval Queue", "Error Log"]
    )

    with tab_exec:
        with session_scope() as session:
            agents = ["All", *list_distinct_agents(session)]

        f1, f2, f3, f4 = st.columns([1.2, 1, 1.8, 0.8])
        with f1:
            selected_agent = st.selectbox("Agent", agents)
        with f2:
            selected_status = st.selectbox("Status", ["All", "success", "failed", "skipped", "running"])
        with f3:
            search_query = st.text_input("Search description or summary", placeholder="e.g. initialize, discovery...")
        with f4:
            page_size = st.selectbox("Rows", [25, 50, 100], index=0)

        with session_scope() as session:
            rows = list_agent_executions(
                session,
                limit=int(page_size),
                agent_name=selected_agent,
                status=selected_status,
                search=search_query or None,
            )

        if not rows:
            st.info("No matching execution records found.")
        else:
            df = pd.DataFrame(
                [
                    {
                        "Execution ID": r.id,
                        "Timestamp (UTC)": r.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                        "Agent": r.agent_name,
                        "Task": r.task_description,
                        "Status": r.execution_status,
                        "Output Summary": r.output_summary,
                        "Error": r.error_details,
                    }
                    for r in rows
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)

    with tab_approvals:
        status_filter = st.selectbox("Filter status", ["pending", "approved", "rejected", "All"], index=0)
        with session_scope() as session:
            approvals = list_approval_requests(session, status=status_filter)

        if not approvals:
            st.info("No approval requests in this queue.")
        else:
            for req in approvals:
                with st.expander(f"[{req.status.upper()}] {req.title} — {req.agent_name} ({req.action_type})"):
                    st.write(req.summary or "No additional summary.")
                    if req.payload_preview:
                        st.json(req.payload_preview)
                    if req.status == "pending":
                        note = st.text_input("Decision note (optional)", key=f"note_{req.id}")
                        b1, b2, _ = st.columns([1, 1, 3])
                        if b1.button("Approve", key=f"app_{req.id}", type="primary"):
                            with session_scope() as session:
                                decide_approval_request(session, req.id, "approved", note=note)
                                ActivityLogger().log_action(
                                    session,
                                    agent_name="human_approval",
                                    task_description=f"Approved request {req.id}: {req.title}",
                                    execution_status="success",
                                    output_summary=note or "Approved by user",
                                )
                            st.rerun()
                        if b2.button("Reject", key=f"rej_{req.id}"):
                            with session_scope() as session:
                                decide_approval_request(session, req.id, "rejected", note=note)
                                ActivityLogger().log_action(
                                    session,
                                    agent_name="human_approval",
                                    task_description=f"Rejected request {req.id}: {req.title}",
                                    execution_status="success",
                                    output_summary=note or "Rejected by user",
                                )
                            st.rerun()

    with tab_errors:
        include_resolved = st.checkbox("Include resolved errors", value=True)
        with session_scope() as session:
            errors = list_errors(session, include_resolved=include_resolved)

        if not errors:
            st.success("Zero errors recorded.")
        else:
            df_err = pd.DataFrame(
                [
                    {
                        "Error ID": e.id,
                        "Timestamp (UTC)": e.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                        "Component": e.component,
                        "Severity": e.severity,
                        "Type": e.error_type,
                        "Message": e.message,
                        "Resolved": e.resolved,
                    }
                    for e in errors
                ]
            )
            st.dataframe(df_err, use_container_width=True, hide_index=True)
