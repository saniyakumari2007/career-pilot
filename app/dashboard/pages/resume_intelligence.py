"""Resume Intelligence dashboard page (Milestone 7)."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from sqlalchemy import select

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import Application, Opportunity
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.resume_repo import (
    approve_resume_version,
    deactivate_resume_version,
    get_active_resume,
    list_resume_analyses,
    list_resume_versions,
    set_active_resume,
    update_resume_extracted_data,
)
from app.database.session import session_scope
from app.services.application_assistant.resume_matcher import match_resume_to_opportunity
from app.services.resume_intelligence.pipeline import ResumeIntelligenceEngine


def render() -> None:
    settings = get_settings()
    render_header(
        "Resume Intelligence",
        "PDF parsing, version history, 10-dimension resume quality review, transparent heuristic ATS checks, and M6 opportunity matching.",
    )

    with session_scope() as session:
        versions = list_resume_versions(session, include_archived=True)
        active = get_active_resume(session)
        opportunities = list(session.scalars(select(Opportunity)).all())
        applications = list(session.scalars(select(Application)).all())
        profile = get_profile(session)
        analyses = list_resume_analyses(session, limit=50)

    active_versions = [v for v in versions if not v.is_archived]
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Resume Versions", len(active_versions), f"{len(versions) - len(active_versions)} archived")
    with k2:
        render_kpi_card("Active Resume", active.version_label if active else "None", active.parse_status if active else "Upload PDF")
    with k3:
        render_kpi_card("Quality Score", f"{active.quality_score:.1f}" if active and active.quality_score is not None else "N/A", "Separate from job fit")
    with k4:
        render_kpi_card("Heuristic ATS", f"{active.ats_score:.1f}" if active and active.ats_score is not None else "N/A", "Not a proprietary ATS")

    tabs = st.tabs(
        [
            "Upload & Parse PDF",
            "Versions & Comparison",
            "Quality & ATS Analysis",
            "Opportunity Matching & M6",
        ]
    )

    # ------------------------------------------------------------------ Tab 1: Upload
    with tabs[0]:
        st.subheader("Upload PDF Resume")
        label = st.text_input("Version Label (e.g., v1-genai-2027)", key="res_ver_label")
        uploaded = st.file_uploader("Select PDF Resume", type=["pdf"], key="res_pdf_up")
        is_base = st.checkbox("Mark as base resume", value=not bool(active_versions), key="res_is_base")
        set_act = st.checkbox("Set as active resume", value=True, key="res_set_act")

        if st.button("Upload & Parse PDF", key="res_upload_btn"):
            if not label.strip() or uploaded is None:
                st.warning("Provide both a version label and a PDF file.")
            else:
                try:
                    with session_scope() as session:
                        row = ResumeIntelligenceEngine(settings=settings).upload_and_parse_pdf(
                            session,
                            version_label=label.strip(),
                            pdf_bytes=uploaded.getvalue(),
                            original_filename=uploaded.name,
                            set_active=set_act,
                            is_base=is_base,
                        )
                    st.success(f"Uploaded '{row.version_label}' (parse_status={row.parse_status}, pages={row.page_count}).")
                    for w in row.parse_warnings:
                        st.warning(w)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Upload failed: {exc}")

        if active:
            st.divider()
            st.subheader(f"Manual Correction — {active.version_label}")
            corr_text = st.text_area("Extracted Text", value=active.extracted_text, height=160, key="res_corr_txt")
            corr_skills = st.text_input("Skills (comma-separated)", value=", ".join(active.extracted_skills or []), key="res_corr_sk")
            corr_projects = st.text_area("Projects (one per line)", value="\n".join(active.extracted_projects or []), height=100, key="res_corr_pr")
            if st.button("Save Manual Corrections & Re-Analyze", key="res_corr_btn"):
                with session_scope() as session:
                    update_resume_extracted_data(
                        session,
                        active.id,
                        extracted_text=corr_text,
                        extracted_skills=[s.strip() for s in corr_skills.split(",") if s.strip()],
                        extracted_projects=[p.strip() for p in corr_projects.splitlines() if p.strip()],
                    )
                    ResumeIntelligenceEngine(settings=settings).run_analysis(session, active.id)
                st.success("Corrections saved and analysis updated.")
                st.rerun()

    # ------------------------------------------------------------------ Tab 2: Versions & Comparison
    with tabs[1]:
        st.subheader("Resume Version History")
        if not versions:
            st.info("No resume versions uploaded yet.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Label": v.version_label,
                            "Active": "Yes" if v.is_active else "No",
                            "Archived": "Yes" if v.is_archived else "No",
                            "Parse": v.parse_status,
                            "Pages": v.page_count,
                            "Quality": f"{v.quality_score:.1f}" if v.quality_score is not None else "N/A",
                            "Heuristic ATS": f"{v.ats_score:.1f}" if v.ats_score is not None else "N/A",
                            "Approval": v.approval_status,
                        }
                        for v in versions
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

            if active_versions:
                v_map = {f"{v.version_label} ({v.parse_status})": v.id for v in active_versions}
                chosen_v = st.selectbox("Manage Version", list(v_map.keys()), key="res_mgr_sel")
                c1, c2, c3 = st.columns(3)
                with c1:
                    if st.button("Set Active", key="res_set_act_btn"):
                        with session_scope() as session:
                            set_active_resume(session, v_map[chosen_v])
                        st.rerun()
                with c2:
                    if st.button("Approve Version", key="res_app_btn"):
                        with session_scope() as session:
                            approve_resume_version(session, v_map[chosen_v])
                        st.rerun()
                with c3:
                    if st.button("Deactivate (Archive)", key="res_arch_btn"):
                        with session_scope() as session:
                            deactivate_resume_version(session, v_map[chosen_v])
                        st.rerun()

            if len(versions) >= 2:
                st.divider()
                st.subheader("Compare Two Versions")
                all_map = {v.version_label: v.id for v in versions}
                ca, cb = st.columns(2)
                with ca:
                    va = st.selectbox("Baseline Version", list(all_map.keys()), index=0, key="res_cmp_a")
                with cb:
                    vb = st.selectbox("Target Version", list(all_map.keys()), index=1, key="res_cmp_b")
                if st.button("Compare", key="res_cmp_btn"):
                    with session_scope() as session:
                        cmp_res = ResumeIntelligenceEngine(settings=settings).compare_versions(
                            session, all_map[va], all_map[vb]
                        )
                    st.write(f"**Added skills:** {', '.join(cmp_res.added_skills) or 'None'}")
                    st.write(f"**Removed skills:** {', '.join(cmp_res.removed_skills) or 'None'}")
                    st.write(f"**Shared skills:** {', '.join(cmp_res.shared_skills) or 'None'}")
                    if cmp_res.quality_delta is not None:
                        st.write(f"**Quality delta:** {cmp_res.quality_delta:+.1f}")

    # ------------------------------------------------------------------ Tab 3: Quality & ATS
    with tabs[2]:
        st.subheader("Quality & Heuristic ATS Assessment")
        if not active:
            st.info("Upload or activate a resume version first.")
        else:
            st.caption(
                "Disclaimer: ATS compatibility scores are transparent heuristic checks of headings, text extractability, "
                "and keyword coverage—never a reproduction or guarantee of any employer's proprietary ATS."
            )
            q_rep = active.quality_report or {}
            a_rep = active.ats_report or {}
            col_q, col_a = st.columns(2)
            with col_q:
                st.markdown(f"**Quality Score:** {active.quality_score or 0:.1f}/100")
                for k, v in (q_rep.get("section_assessments") or {}).items():
                    st.write(f"- **{k.replace('_', ' ').title()}:** {v}")
                if q_rep.get("missing_information"):
                    st.warning("Missing: " + " | ".join(q_rep["missing_information"]))
            with col_a:
                st.markdown(f"**Heuristic ATS Score:** {active.ats_score or 0:.1f}/100")
                for k, v in (a_rep.get("checks") or {}).items():
                    st.write(f"- **{k.replace('_', ' ').title()}:** {v}")
                for rec in a_rep.get("recommendations") or []:
                    st.info(rec)

    # ------------------------------------------------------------------ Tab 4: Opportunity Match & M6
    with tabs[3]:
        st.subheader("Opportunity Matching & M6 Application Reassessment")
        if not active or not opportunities:
            st.info("Requires an active resume version and at least one discovered opportunity.")
        else:
            opp_map = {f"{o.company_name} — {o.position}": o for o in opportunities}
            sel_opp_lbl = st.selectbox("Compare Active Resume Against Opportunity", list(opp_map.keys()), key="res_opp_sel")
            sel_opp = opp_map[sel_opp_lbl]
            m_res = match_resume_to_opportunity(opportunity=sel_opp, profile=profile, resume_version=active)
            st.write(f"**Suitability Match:** {m_res.match_score:.1f}% ({m_res.confidence} confidence)")
            st.write(f"**Matched Skills:** {', '.join(m_res.matched_skills) or 'None'}")
            st.write(f"**Missing Skills (do NOT fabricate):** {', '.join(m_res.missing_skills) or 'None'}")

        if active_versions and applications:
            st.divider()
            st.subheader("Reassess M6 Application (Preserves Historical Assessments)")
            app_map = {f"{a.company_name} — {a.position} [{a.status}]": a.id for a in applications}
            ver_map = {v.version_label: v.id for v in active_versions}
            r1, r2 = st.columns(2)
            with r1:
                sel_app = st.selectbox("Application", list(app_map.keys()), key="res_m6_app")
            with r2:
                sel_ver = st.selectbox("Resume Version", list(ver_map.keys()), key="res_m6_ver")
            if st.button("Reassess Application", key="res_m6_btn"):
                with session_scope() as session:
                    new_m = ResumeIntelligenceEngine(settings=settings).reassess_application_with_resume(
                        session,
                        application_id=app_map[sel_app],
                        resume_version_id=ver_map[sel_ver],
                    )
                st.success(f"Reassessed: {new_m.match_score:.1f}% ({new_m.confidence}). Prior snapshot preserved.")
                st.rerun()

        if analyses:
            st.divider()
            st.subheader("Preserved Assessment History")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Type": h.analysis_type,
                            "Score": f"{h.score:.1f}" if h.score is not None else "N/A",
                            "Summary": h.summary,
                            "At": h.created_at.isoformat() if h.created_at else "",
                        }
                        for h in analyses
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
