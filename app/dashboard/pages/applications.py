"""Intelligent Application Assistant dashboard page (Milestone 6)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st
from sqlalchemy import select

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import APPLICATION_STATUSES, Opportunity, ResumeVersion
from app.database.repositories.application_repo import (
    ALLOWED_STATUS_TRANSITIONS,
    approve_application_for_submission,
    delete_application,
    list_applications,
    list_status_history,
    transition_application_status,
    update_application_fields,
)
from app.database.session import session_scope
from app.services.application_assistant.deadline_monitor import (
    local_today,
    monitor_application_deadlines,
)
from app.services.application_assistant.pipeline import (
    ApplicationAssistantEngine,
    get_application_research_context,
)
from app.utils.security import is_safe_http_url


def render() -> None:
    settings = get_settings()
    render_header(
        "Intelligent Application Assistant",
        "End-to-end internship application preparation, conservative eligibility verification, resume matching, deadline monitoring, and manual submission tracking.",
    )
    st.info(
        "Safety & Approval Policy: CAREER PILOT never submits applications, uploads documents, or bypasses website controls automatically. "
        "Marking an application as Submitted requires explicit approval and manual confirmation."
    )

    with session_scope() as session:
        apps = list_applications(session, limit=500)
        opportunities = list(session.scalars(select(Opportunity)).all())
        resumes = list(session.scalars(select(ResumeVersion)).all())

    today = local_today(settings.app_timezone)
    app_by_id = {a.id: a for a in apps}
    opp_by_id = {o.id: o for o in opportunities}

    # --- Overview KPIs ---
    prep_count = sum(1 for a in apps if a.status in ("Saved", "Researching", "Preparing", "Ready for Review", "Ready to Apply"))
    sub_count = sum(1 for a in apps if a.status == "Submitted")
    int_count = sum(1 for a in apps if a.status == "Interview")
    offer_count = sum(1 for a in apps if a.status in ("Offer", "Selected"))
    rej_count = sum(1 for a in apps if a.status == "Rejected")
    exp_count = sum(1 for a in apps if a.status == "Expired")
    upcoming_count = sum(
        1 for a in apps
        if a.deadline is not None
        and (a.deadline - today).days >= 0
        and (a.deadline - today).days <= 7
        and a.status not in ("Submitted", "Rejected", "Withdrawn", "Expired")
    )

    c1, c2, c3, c4, c5, c6, c7, c8 = st.columns(8)
    with c1:
        render_kpi_card("Total", len(apps), "Tracked")
    with c2:
        render_kpi_card("Preparing", prep_count, "In progress")
    with c3:
        render_kpi_card("Submitted", sub_count, "Confirmed")
    with c4:
        render_kpi_card("Interviews", int_count, "Active")
    with c5:
        render_kpi_card("Offers", offer_count, "Received")
    with c6:
        render_kpi_card("Rejected", rej_count, "Closed")
    with c7:
        render_kpi_card("Due <=7d", upcoming_count, "Approaching")
    with c8:
        render_kpi_card("Expired", exp_count, "Past deadline")

    tabs = st.tabs(
        [
            "Application Tracker",
            "Create / Prepare",
            "Application Details",
            "Preparation Workspace",
            "Deadline Center",
        ]
    )

    # ------------------------------------------------------------------ Tab 1: Tracker
    with tabs[0]:
        st.subheader("Application Tracker")
        f1, f2, f3 = st.columns([2, 1, 1])
        with f1:
            q = st.text_input("Search company, position, or notes", key="app_search_q")
        with f2:
            status_filter = st.selectbox("Status", ["All"] + list(APPLICATION_STATUSES), key="app_status_filter")
        with f3:
            elig_filter = st.selectbox("Eligibility", ["All", "eligible", "needs_verification", "ineligible"], key="app_elig_filter")

        filtered = []
        for a in apps:
            if status_filter != "All" and a.status != status_filter:
                continue
            if elig_filter != "All" and a.eligibility_status != elig_filter:
                continue
            if q.strip():
                hay = f"{a.company_name} {a.position} {a.notes}".lower()
                if q.strip().lower() not in hay:
                    continue
            filtered.append(a)

        if not filtered:
            st.info("No applications match the current filters. Create one from an opportunity or manually in the next tab.")
        else:
            rows = [
                {
                    "Company": a.company_name,
                    "Position": a.position,
                    "Status": a.status,
                    "Eligibility": a.eligibility_status,
                    "Resume Match": f"{a.resume_match_score:.1f}%" if a.resume_match_score is not None else "N/A",
                    "Deadline": a.deadline.isoformat() if a.deadline else "Missing",
                    "Approval": a.approval_status,
                    "Mock": "Yes" if a.is_mock else "No",
                }
                for a in filtered
            ]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------ Tab 2: Create / Prepare
    with tabs[1]:
        st.subheader("Create & Prepare Application")
        left, right = st.columns(2)
        with left:
            st.markdown("**From Discovered Opportunity**")
            unlinked_opps = [o for o in opportunities]
            if not unlinked_opps:
                st.info("No discovered opportunities in the database yet.")
            else:
                opp_map = {f"{o.company_name} — {o.position} ({o.location})": o.id for o in unlinked_opps}
                chosen_opp = st.selectbox("Select Opportunity", list(opp_map.keys()), key="app_from_opp")
                if st.button("Prepare Application from Opportunity", key="app_prep_opp_btn"):
                    try:
                        with session_scope() as session:
                            res = ApplicationAssistantEngine(settings=settings).prepare_from_opportunity(
                                session, opp_map[chosen_opp]
                            )
                        st.success(
                            f"Application {res.application_id} ({'created' if res.created else 'updated'}): "
                            f"Eligibility={res.eligibility.result}, Match={res.resume_match.match_score:.1f}%"
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Could not prepare application: {exc}")

        with right:
            st.markdown("**Manual Application Entry**")
            m_comp = st.text_input("Company Name", key="app_m_comp")
            m_pos = st.text_input("Position Title", key="app_m_pos")
            m_url = st.text_input("Official Application URL", key="app_m_url")
            m_has_dl = st.checkbox("Has verified deadline?", value=False, key="app_m_has_dl")
            m_dl = st.date_input("Deadline", value=today, disabled=not m_has_dl, key="app_m_dl")
            m_desc = st.text_area("Job Description / Eligibility Notes", key="app_m_desc", height=100)
            if st.button("Create & Prepare Manual Application", key="app_m_btn"):
                try:
                    with session_scope() as session:
                        res = ApplicationAssistantEngine(settings=settings).prepare_manual_application(
                            session,
                            company_name=m_comp,
                            position=m_pos,
                            official_form_url=m_url,
                            deadline=m_dl if m_has_dl else None,
                            description=m_desc,
                        )
                    st.success(f"Manual application {res.application_id} prepared (Eligibility={res.eligibility.result}).")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Manual creation failed: {exc}")

    # ------------------------------------------------------------------ Tab 3: Details & Status
    with tabs[2]:
        st.subheader("Application Details, Research Context & Status Control")
        if not apps:
            st.info("No applications created yet.")
        else:
            app_labels = {f"{a.company_name} — {a.position} [{a.status}]": a.id for a in apps}
            sel_label = st.selectbox("Select Application", list(app_labels.keys()), key="app_det_sel")
            sel_app = app_by_id[app_labels[sel_label]]

            with session_scope() as session:
                ctx = get_application_research_context(session, sel_app)
                hist = list_status_history(session, sel_app.id)

            d1, d2 = st.columns([2, 1])
            with d1:
                st.write(f"**Status:** `{sel_app.status}` | **Approval:** `{sel_app.approval_status}` | **Eligibility:** `{sel_app.eligibility_status}`")
                if sel_app.official_form_url and is_safe_http_url(sel_app.official_form_url):
                    st.markdown(f"[Official Application Form]({sel_app.official_form_url})")
                elig_det = sel_app.eligibility_details or {}
                if elig_det:
                    st.caption(f"Eligibility Reasoning ({elig_det.get('confidence', 'N/A')} confidence): {elig_det.get('reasoning', '')}")
                    if elig_det.get("missing_information"):
                        st.warning("Missing eligibility info: " + " | ".join(elig_det["missing_information"]))
                match_det = sel_app.resume_match_details or {}
                if match_det:
                    st.write(f"**Resume Match:** {match_det.get('match_score', 0):.1f}% ({match_det.get('confidence', 'N/A')} confidence)")
                    st.caption("Matched: " + (", ".join(match_det.get("matched_skills", [])) or "None"))
                if ctx["company"]:
                    st.write(f"**Company Intelligence:** {ctx['company'].name} (Priority {ctx['company'].company_priority_score:.1f}/100)")
                if ctx["recruiters"]:
                    st.write("**Linked Contacts:** " + ", ".join(f"{r.name} ({r.role})" for r in ctx["recruiters"]))

            with d2:
                st.write("**Status & Approval Actions**")
                if sel_app.approval_status != "approved":
                    if st.button("Approve Package for Submission", key=f"app_approve_{sel_app.id}"):
                        with session_scope() as session:
                            approve_application_for_submission(session, sel_app.id)
                        st.rerun()

                allowed = list(ALLOWED_STATUS_TRANSITIONS.get(sel_app.status, ()))
                if allowed:
                    next_st = st.selectbox("Transition To", allowed, key=f"app_next_{sel_app.id}")
                    conf_text = st.text_input("Confirmation / Reason", key=f"app_conf_{sel_app.id}")
                    confirm_sub = False
                    if next_st == "Submitted":
                        confirm_sub = st.checkbox("I explicitly confirm I manually submitted this application.", key=f"app_subchk_{sel_app.id}")
                    if st.button("Update Status", key=f"app_upd_{sel_app.id}"):
                        try:
                            with session_scope() as session:
                                transition_application_status(
                                    session,
                                    sel_app.id,
                                    next_st,
                                    changed_by="user",
                                    reason=conf_text,
                                    user_confirmed_submission=confirm_sub,
                                    confirmation_details=conf_text,
                                )
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

                if st.button("Delete Application", key=f"app_del_{sel_app.id}"):
                    with session_scope() as session:
                        delete_application(session, sel_app.id)
                    st.rerun()

            if hist:
                st.write("**Status History**")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "From": h.from_status or "(Created)",
                                "To": h.to_status,
                                "By": h.changed_by,
                                "Reason": h.reason,
                                "At": h.changed_at.isoformat() if h.changed_at else "",
                            }
                            for h in hist
                        ]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

    # ------------------------------------------------------------------ Tab 4: Preparation Workspace
    with tabs[3]:
        st.subheader("Preparation Workspace")
        if not apps:
            st.info("Create an application first to edit cover letters, form answers, and document checklists.")
        else:
            prep_labels = {f"{a.company_name} — {a.position}": a.id for a in apps}
            p_sel = st.selectbox("Select Application", list(prep_labels.keys()), key="app_prep_ws_sel")
            p_app = app_by_id[prep_labels[p_sel]]

            edited_cl = st.text_area("Cover Letter Draft", value=p_app.cover_letter_draft, height=180, key=f"app_cl_{p_app.id}")
            if st.button("Save Cover Letter Draft", key=f"app_save_cl_{p_app.id}"):
                with session_scope() as session:
                    update_application_fields(session, p_app.id, cover_letter_draft=edited_cl)
                st.success("Cover letter draft saved.")

            if p_app.prepared_answers:
                st.write("**Mapped Form Fields**")
                st.dataframe(
                    pd.DataFrame(
                        [{"Field": k, "Suggested Value": v} for k, v in p_app.prepared_answers.items()]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

            if p_app.documents_checklist:
                st.write("**Required Documents Checklist**")
                st.dataframe(pd.DataFrame(p_app.documents_checklist), use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------ Tab 5: Deadline Center
    with tabs[4]:
        st.subheader(f"Deadline Center ({settings.app_timezone})")
        if st.button("Run Deadline & Expiry Check", key="app_dl_check_btn"):
            with session_scope() as session:
                dl_res = monitor_application_deadlines(session, settings=settings)
            st.success(
                f"Checked {dl_res.checked_count} application(s): "
                f"{len(dl_res.approaching_alerts)} new alert(s), "
                f"{len(dl_res.expired_updated)} marked Expired, "
                f"{len(dl_res.missing_deadlines)} missing deadline."
            )
            if dl_res.approaching_alerts:
                for alert in dl_res.approaching_alerts:
                    st.warning(alert.message)

        missing_apps = [a for a in apps if a.deadline is None and a.status not in ("Submitted", "Rejected", "Withdrawn", "Expired")]
        if missing_apps:
            st.write("**Applications Missing Verified Deadline**")
            for ma in missing_apps:
                st.write(f"- {ma.company_name} — {ma.position} (`{ma.status}`)")
