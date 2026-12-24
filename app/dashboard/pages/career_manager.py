"""Career Manager & Automation dashboard page (Milestone 9)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.agents.langgraph_manager import (
    WORKFLOW_TYPES,
    CareerManagerGraph,
    cancel_workflow,
    pause_workflow,
)
from app.agents.registry import AGENT_REGISTRY
from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.repositories.activity_repo import (
    decide_approval_request,
    list_approval_requests,
)
from app.database.repositories.workflow_repo import (
    list_node_executions,
    list_scheduler_history,
    list_scheduler_jobs,
    list_workflow_executions,
    toggle_scheduler_job,
)
from app.database.session import session_scope
from app.services.scheduler_service import get_scheduler_singleton


def render() -> None:
    settings = get_settings()
    sched = get_scheduler_singleton(settings)
    render_header(
        "Career Manager & Automation",
        "LangGraph multi-agent orchestration, durable workflow execution, APScheduler background jobs, and approval-gated control.",
    )

    with session_scope() as session:
        sched.sync_job_definitions(session)
        workflows = list_workflow_executions(session, limit=100)
        jobs = list_scheduler_jobs(session)
        sch_history = list_scheduler_history(session, limit=50)
        approvals = list_approval_requests(session, status="pending", limit=50)

    active_wf = sum(1 for w in workflows if w.status in ("running", "awaiting_approval", "paused"))
    done_wf = sum(1 for w in workflows if w.status == "completed")
    fail_wf = sum(1 for w in workflows if w.status == "failed")

    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        render_kpi_card("Scheduler", "Running" if sched.is_running else "Stopped", "Paused" if sched.is_paused else settings.app_timezone)
    with k2:
        render_kpi_card("Active Workflows", active_wf, f"{len(workflows)} total")
    with k3:
        render_kpi_card("Completed", done_wf, "Workflows")
    with k4:
        render_kpi_card("Failed", fail_wf, "Needs review")
    with k5:
        render_kpi_card("Pending Approvals", len(approvals), "Human-in-the-loop")

    tabs = st.tabs(
        [
            "Workflow Center",
            "Execution Monitor",
            "Scheduler Center",
            "Approval Center",
            "System Health",
        ]
    )

    # ------------------------------------------------------------------ Tab 1: Workflow Center
    with tabs[0]:
        st.subheader("Execute & Manage LangGraph Workflows")
        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            sel_type = st.selectbox("Workflow Type", list(WORKFLOW_TYPES), key="cm_wf_type")
        with c2:
            sel_mode = st.selectbox("Execution Mode", ["mock", "live"], key="cm_wf_mode")
        with c3:
            if st.button("Start Workflow", key="cm_start_wf", type="primary"):
                with session_scope() as session:
                    wf = CareerManagerGraph(session, settings=settings).run_workflow(
                        workflow_type=sel_type,  # type: ignore[arg-type]
                        mode=sel_mode,  # type: ignore[arg-type]
                    )
                st.success(f"Workflow {wf.id} finished with status `{wf.status}`.")
                st.rerun()

        if workflows:
            wf_map = {f"{w.workflow_type} ({w.id}) [{w.status}]": w for w in workflows}
            chosen_lbl = st.selectbox("Manage Existing Workflow", list(wf_map.keys()), key="cm_mgr_wf")
            cur_wf = wf_map[chosen_lbl]
            b1, b2, b3, b4 = st.columns(4)
            with b1:
                if st.button("Pause", key="cm_wf_pause"):
                    with session_scope() as session:
                        pause_workflow(session, cur_wf.id)
                    st.rerun()
            with b2:
                if st.button("Resume / Retry", key="cm_wf_retry"):
                    with session_scope() as session:
                        CareerManagerGraph(session, settings=settings).run_workflow(
                            workflow_type=cur_wf.workflow_type,  # type: ignore[arg-type]
                            mode=cur_wf.mode,  # type: ignore[arg-type]
                            idempotency_key=cur_wf.idempotency_key,
                        )
                    st.rerun()
            with b3:
                if st.button("Cancel", key="cm_wf_cancel"):
                    with session_scope() as session:
                        cancel_workflow(session, cur_wf.id)
                    st.rerun()

    # ------------------------------------------------------------------ Tab 2: Execution Monitor
    with tabs[1]:
        st.subheader("Workflow & Node-Level Execution History")
        if not workflows:
            st.info("No workflows executed yet.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "ID": w.id,
                            "Type": w.workflow_type,
                            "Mode": w.mode,
                            "Status": w.status,
                            "Completed Nodes": len(w.completed_nodes or []),
                            "Failed Nodes": len(w.failed_nodes or []),
                            "Retries": w.retry_count,
                            "Approval": "Yes" if w.approval_required else "No",
                        }
                        for w in workflows
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
            sel_mon = st.selectbox("Inspect Node Executions", [w.id for w in workflows], key="cm_mon_id")
            with session_scope() as session:
                nodes = list_node_executions(session, sel_mon)
            if nodes:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Node": n.node_name,
                                "Status": n.status,
                                "Retries": n.retry_count,
                                "Duration (ms)": n.duration_ms,
                                "Output": n.output_summary,
                                "Error": n.error_details,
                            }
                            for n in nodes
                        ]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

    # ------------------------------------------------------------------ Tab 3: Scheduler Center
    with tabs[2]:
        st.subheader(f"APScheduler Jobs ({settings.app_timezone})")
        s1, s2, s3 = st.columns(3)
        with s1:
            if st.button("Pause Scheduler", key="cm_sch_pause", disabled=not sched.is_running):
                sched.pause()
                st.rerun()
        with s2:
            if st.button("Resume Scheduler", key="cm_sch_resume", disabled=not sched.is_running):
                sched.resume()
                st.rerun()
        with s3:
            st.caption("Start/stop managed background scheduler via CLI `python main.py scheduler-start`.")

        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Job ID": j.job_id,
                        "Name": j.job_name,
                        "Workflow": j.workflow_type,
                        "Schedule": j.schedule_spec,
                        "Enabled": j.enabled,
                        "Last Status": j.last_status,
                        "Next Run": j.next_run_at.isoformat() if j.next_run_at else "Not scheduled",
                    }
                    for j in jobs
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

        if jobs:
            j_sel = st.selectbox("Toggle Job", [j.job_id for j in jobs], key="cm_job_tog")
            j_obj = next(j for j in jobs if j.job_id == j_sel)
            if st.button("Disable Job" if j_obj.enabled else "Enable Job", key="cm_job_btn"):
                with session_scope() as session:
                    toggle_scheduler_job(session, j_sel, not j_obj.enabled)
                st.rerun()

        if sch_history:
            st.write("**Recent Scheduler Runs**")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Job": h.job_id,
                            "Status": h.status,
                            "Workflow": h.workflow_execution_id or "",
                            "Duration (ms)": h.duration_ms,
                            "At": h.executed_at.isoformat() if h.executed_at else "",
                        }
                        for h in sch_history
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

    # ------------------------------------------------------------------ Tab 4: Approval Center
    with tabs[3]:
        st.subheader("Pending External Action Approvals")
        if not approvals:
            st.info("No pending approval requests.")
        else:
            for apr in approvals:
                with st.expander(f"[{apr.action_type}] {apr.title}"):
                    st.write(apr.summary)
                    st.json(apr.payload_preview)
                    a1, a2 = st.columns(2)
                    with a1:
                        if st.button("Approve", key=f"cm_apr_ok_{apr.id}"):
                            with session_scope() as session:
                                decide_approval_request(session, apr.id, "approved", note="Approved via Career Manager UI")
                            st.rerun()
                    with a2:
                        if st.button("Reject", key=f"cm_apr_no_{apr.id}"):
                            with session_scope() as session:
                                decide_approval_request(session, apr.id, "rejected", note="Rejected via Career Manager UI")
                            st.rerun()

    # ------------------------------------------------------------------ Tab 5: System Health
    with tabs[4]:
        st.subheader("Agent Registry & Configuration Health")
        st.json(settings.safe_summary())
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Agent": a.name,
                        "Milestone": a.milestone,
                        "Status": a.status,
                        "Requires Approval": a.requires_approval,
                    }
                    for a in AGENT_REGISTRY
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
