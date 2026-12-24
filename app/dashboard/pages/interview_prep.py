"""Interview Preparation Assistant dashboard page (Milestone 8)."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from sqlalchemy import select

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import Opportunity
from app.database.repositories.interview_repo import (
    list_dsa_problems,
    list_interview_sessions,
    list_roadmap_tasks,
    list_session_questions,
    update_dsa_practice_status,
    update_roadmap_task_status,
)
from app.database.session import session_scope
from app.services.interview_prep.dsa_bank import seed_dsa_catalog
from app.services.interview_prep.pipeline import InterviewPrepEngine


def render() -> None:
    settings = get_settings()
    render_header(
        "Interview Preparation Assistant",
        "Role-grounded question generation, Java DSA practice across 13 topics, text-based mock interviews, and realistic prep roadmaps.",
    )

    with session_scope() as session:
        seed_dsa_catalog(session)
        sessions = list_interview_sessions(session, limit=100)
        dsa_items = list_dsa_problems(session, limit=100)
        roadmap = list_roadmap_tasks(session, limit=100)
        opportunities = list(session.scalars(select(Opportunity)).all())

    completed_sessions = sum(1 for s in sessions if s.status == "completed")
    dsa_done = sum(1 for d in dsa_items if d.status == "completed")
    pending_tasks = sum(1 for t in roadmap if t.status == "pending")

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Mock Sessions", len(sessions), f"{completed_sessions} completed")
    with k2:
        render_kpi_card("DSA Topics", len(dsa_items), f"{dsa_done} completed")
    with k3:
        render_kpi_card("Roadmap Tasks", pending_tasks, "Pending practice")
    with k4:
        avg = (
            round(sum(s.overall_score or 0.0 for s in sessions if s.overall_score is not None) / max(1, sum(1 for s in sessions if s.overall_score is not None)), 1)
            if any(s.overall_score is not None for s in sessions)
            else None
        )
        render_kpi_card("Avg Mock Score", f"{avg:.1f}%" if avg is not None else "N/A", "6-criteria text eval")

    tabs = st.tabs(
        [
            "Mock Interview & Question Bank",
            "DSA Practice (Java)",
            "Preparation Roadmap",
            "Interview History",
        ]
    )

    # ------------------------------------------------------------------ Tab 1: Mock Interview
    with tabs[0]:
        st.subheader("Start Grounded Mock Interview Session")
        opp_map = {"(General AI/ML & GenAI Intern)": None}
        for o in opportunities:
            opp_map[f"{o.company_name} — {o.position}"] = o.id

        c1, c2, c3 = st.columns(3)
        with c1:
            sel_opp = st.selectbox("Target Opportunity", list(opp_map.keys()), key="iv_opp")
        with c2:
            sel_diff = st.selectbox("Difficulty", ["easy", "medium", "hard"], index=1, key="iv_diff")
        with c3:
            sel_cat = st.selectbox(
                "Category",
                [
                    "All (Mixed)",
                    "technical_fundamentals",
                    "programming_concepts",
                    "dsa_problem_solving",
                    "project_based",
                    "resume_based",
                    "job_description_specific",
                    "company_and_role_research",
                    "behavioral",
                    "scenario_based",
                ],
                key="iv_cat",
            )

        if st.button("Generate Interview Session", key="iv_start_btn"):
            cat_arg = None if sel_cat == "All (Mixed)" else sel_cat
            with session_scope() as session:
                ivs, qs = InterviewPrepEngine(settings=settings).start_mock_session(
                    session,
                    category=cat_arg,  # type: ignore[arg-type]
                    difficulty=sel_diff,
                    opportunity_id=opp_map[sel_opp],
                )
            st.success(f"Created session {ivs.id} with {len(qs)} grounded question(s).")
            st.rerun()

        if sessions:
            s_map = {f"{s.target_role} [{s.status}] ({s.id})": s for s in sessions}
            chosen_s = st.selectbox("Active Session Workspace", list(s_map.keys()), key="iv_sess_sel")
            cur_sess = s_map[chosen_s]
            with session_scope() as session:
                qs = list_session_questions(session, cur_sess.id)

            for q in qs:
                with st.expander(f"[{q.category}] {q.relevant_skill} — {q.evaluation_status}"):
                    st.write(q.question_text)
                    st.caption(f"Why it matters: {q.why_it_matters} | Structure: {q.suggested_structure}")
                    ans = st.text_area("Your Answer (Text-based evaluation)", value=q.user_answer, key=f"iv_ans_{q.id}", height=110)
                    if st.button("Submit & Evaluate Answer", key=f"iv_eval_{q.id}"):
                        with session_scope() as session:
                            ev = InterviewPrepEngine(settings=settings).submit_and_evaluate_answer(
                                session, question_id=q.id, user_answer=ans
                            )
                        st.info(f"Score: {ev.score:.1f}/100 ({ev.evaluation_status}) — {ev.feedback}")
                        st.rerun()
                    if q.evaluation_score is not None:
                        st.write(f"**Score:** {q.evaluation_score:.1f}/100 | **Feedback:** {q.feedback}")

    # ------------------------------------------------------------------ Tab 2: DSA Practice
    with tabs[1]:
        st.subheader("Structured DSA Practice (Java Primary)")
        topics = sorted({d.topic for d in dsa_items})
        sel_topic = st.selectbox("Filter Topic", ["All"] + topics, key="dsa_topic")
        filtered_dsa = [d for d in dsa_items if sel_topic == "All" or d.topic == sel_topic]

        for d in filtered_dsa:
            with st.expander(f"{d.topic}: {d.problem_title} ({d.difficulty}) — {d.status}"):
                st.write(d.problem_statement)
                st.caption(f"Constraints: {d.constraints_text} | Complexity: Time {d.time_complexity}, Space {d.space_complexity}")
                st.write("**Hints:** " + " | ".join(d.hints or []))
                st.write(f"**Expected Approach:** {d.expected_approach}")
                notes = st.text_area("Your Java Solution Notes", value=d.user_solution_notes, key=f"dsa_notes_{d.id}", height=90)
                col_a, col_b = st.columns(2)
                with col_a:
                    if st.button("Mark Attempted", key=f"dsa_att_{d.id}"):
                        with session_scope() as session:
                            update_dsa_practice_status(session, d.id, status="attempted", user_solution_notes=notes)
                        st.rerun()
                with col_b:
                    if st.button("Mark Completed (Requires Notes)", key=f"dsa_cmp_{d.id}"):
                        try:
                            with session_scope() as session:
                                update_dsa_practice_status(session, d.id, status="completed", user_solution_notes=notes)
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

    # ------------------------------------------------------------------ Tab 3: Roadmap
    with tabs[2]:
        st.subheader("Personalized Preparation Roadmap")
        if st.button("Generate / Refresh Realistic Roadmap", key="iv_rm_btn"):
            with session_scope() as session:
                created = InterviewPrepEngine(settings=settings).build_personalized_roadmap(session)
            st.success(f"Added {len(created)} roadmap task(s).")
            st.rerun()

        if not roadmap:
            st.info("Click above to generate a realistic daily/weekly preparation roadmap.")
        else:
            for t in roadmap:
                c_left, c_right = st.columns([4, 1])
                with c_left:
                    st.write(f"**[{t.cadence.upper()}] {t.title}** — `{t.status}` ({t.rationale})")
                with c_right:
                    if t.status == "pending" and st.button("Complete", key=f"rm_done_{t.id}"):
                        with session_scope() as session:
                            update_roadmap_task_status(session, t.id, "completed")
                        st.rerun()

    # ------------------------------------------------------------------ Tab 4: History
    with tabs[3]:
        st.subheader("Interview Performance History")
        if not sessions:
            st.info("No mock interview sessions recorded yet.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Role": s.target_role,
                            "Category": s.category,
                            "Difficulty": s.difficulty,
                            "Status": s.status,
                            "Score": f"{s.overall_score:.1f}%" if s.overall_score is not None else "Pending",
                            "Weak Topics": ", ".join(s.weak_topics or []) or "None",
                        }
                        for s in sessions
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
