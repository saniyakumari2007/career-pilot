"""Skill Gap Analysis & Learning Roadmap dashboard page (Milestone 7)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.repositories.skill_repo import (
    VALID_LEARNING_STATUSES,
    list_skills,
    update_learning_progress,
)
from app.database.session import session_scope
from app.services.skill_gap.analyzer import SkillGapEngine


def render() -> None:
    render_header(
        "Skill Gap Analysis & Learning Roadmap",
        "Evidence-based skill classification, opportunity demand aggregation, and prioritized practical learning steps.",
    )

    if st.button("Run Skill Gap Analysis", key="sg_run_btn"):
        with session_scope() as session:
            rep = SkillGapEngine().run_analysis(session, persist=True)
        st.success(
            f"Analyzed {rep.opportunities_analyzed} opportunity/opportunities against active resume '{rep.active_resume_label}'."
        )
        st.rerun()

    with session_scope() as session:
        skills = list_skills(session, limit=200)

    demo_cnt = sum(1 for s in skills if s.evidence_status == "demonstrated")
    listed_cnt = sum(1 for s in skills if s.evidence_status == "listed_not_demonstrated")
    missing_cnt = sum(1 for s in skills if s.evidence_status == "missing")

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Skills Tracked", len(skills), "Catalog & demand")
    with k2:
        render_kpi_card("Demonstrated", demo_cnt, "Project/user evidence")
    with k3:
        render_kpi_card("Listed Only", listed_cnt, "Needs project proof")
    with k4:
        render_kpi_card("Missing", missing_cnt, "Priority gaps")

    tabs = st.tabs(["Skill Inventory & Gaps", "Learning Roadmap & Progress"])

    with tabs[0]:
        if not skills:
            st.info("Click 'Run Skill Gap Analysis' above to evaluate skills against discovered opportunities and your active resume.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Skill": s.name,
                            "Category": s.category,
                            "Evidence Status": s.evidence_status,
                            "Learning Status": s.learning_status,
                            "Demand Count": s.demand_count,
                            "Priority": f"{s.priority.upper()} ({s.priority_score:.0f})",
                        }
                        for s in skills
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

    with tabs[1]:
        if not skills:
            st.info("Run Skill Gap Analysis first to generate your prioritized learning roadmap.")
        else:
            sk_map = {f"{s.name} [{s.evidence_status} | {s.learning_status}]": s for s in skills}
            chosen_lbl = st.selectbox("Select Skill", list(sk_map.keys()), key="sg_sk_sel")
            sk = sk_map[chosen_lbl]
            rd = sk.roadmap_details or {}

            st.write(f"**Why it matters:** {rd.get('why_it_matters', 'Relevant to target AI/ML/SWE roles.')}")
            st.write(f"**Current evidence:** {rd.get('current_evidence', sk.evidence_notes or 'None recorded')}")
            st.write(f"**Practical exercise:** {rd.get('practical_exercise', sk.learning_recommendation)}")
            if rd.get("reputable_resources"):
                st.write("**Suggested free resources:** " + " | ".join(rd["reputable_resources"]))

            st.divider()
            new_status = st.selectbox("Update Learning Status", list(VALID_LEARNING_STATUSES), key="sg_new_st")
            ev_notes = st.text_input(
                "Evidence Notes (required to mark 'demonstrated')",
                value=sk.evidence_notes,
                key="sg_ev_notes",
            )
            if st.button("Save Progress", key="sg_save_btn"):
                try:
                    with session_scope() as session:
                        update_learning_progress(
                            session,
                            sk.id,
                            learning_status=new_status,
                            evidence_notes=ev_notes,
                        )
                    st.success("Learning progress updated.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
