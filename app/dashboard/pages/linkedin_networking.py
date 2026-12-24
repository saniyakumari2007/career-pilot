"""LinkedIn Networking & Professional Relationship Assistant dashboard page (Milestone 5)."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from sqlalchemy import select

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import (
    NETWORKING_CATEGORIES,
    NETWORKING_STATUSES,
    Company,
    NetworkingHistory,
    Opportunity,
    Recruiter,
    RecruiterOpportunityLink,
)
from app.database.repositories.company_repo import list_companies
from app.database.repositories.networking_repo import (
    approve_networking_record,
    delete_networking_record,
    list_follow_up_candidates,
    list_networking_records,
    mark_connected,
    mark_manually_sent,
    mark_replied,
    update_networking_record,
)
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.recruiter_repo import list_recruiters
from app.database.session import session_scope
from app.services.linkedin_networking.follow_up import prepare_due_follow_ups
from app.services.linkedin_networking.pipeline import (
    generate_and_save_networking_message,
    run_linkedin_discovery_pipeline,
)
from app.services.linkedin_networking.relevance import score_networking_relevance
from app.services.linkedin_networking.schemas import LinkedInMessageRequest
from app.utils.security import is_safe_http_url


def render() -> None:
    settings = get_settings()
    render_header(
        "LinkedIn Networking Assistant",
        "Compliance-first professional discovery, deterministic relevance scoring, grounded message drafts, and manual outreach tracking.",
    )
    st.info(
        "Compliance & Manual-Send Policy: CAREER PILOT never scrapes LinkedIn, never logs in automatically, "
        "and never sends connection requests or messages. All messages require manual copy/send and explicit confirmation."
    )

    with session_scope() as session:
        recruiters = list_recruiters(session, limit=500)
        companies = {c.id: c for c in list_companies(session, limit=500)}
        opportunities = {o.id: o for o in session.scalars(select(Opportunity)).all()}
        links = list(session.scalars(select(RecruiterOpportunityLink)).all())
        networking_records = list_networking_records(session, limit=500)
        due_follow_ups = list_follow_up_candidates(session)
        profile = get_profile(session)

    rec_by_id: dict[str, Recruiter] = {r.id: r for r in recruiters}
    links_by_rec: dict[str, list[RecruiterOpportunityLink]] = {}
    for lnk in links:
        links_by_rec.setdefault(lnk.recruiter_id, []).append(lnk)

    relevance_by_rec = {
        r.id: score_networking_relevance(
            r,
            company=companies.get(r.company_id) if r.company_id else None,
            opportunity=opportunities.get(r.opportunity_id) if r.opportunity_id else None,
            profile=profile,
        )
        for r in recruiters
    }

    # --- Overview KPIs ---
    verified_count = sum(1 for r in recruiters if r.verification_status == "verified")
    high_rel_count = sum(1 for rel in relevance_by_rec.values() if rel.score >= 70.0)
    generated_count = len(networking_records)
    sent_count = sum(1 for n in networking_records if n.status == "Manually Sent")
    connected_count = sum(1 for n in networking_records if n.status == "Connected")

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1:
        render_kpi_card("Professionals", len(recruiters), "Identified contacts")
    with k2:
        render_kpi_card("Verified", verified_count, "Publicly verified")
    with k3:
        render_kpi_card("High Relevance", high_rel_count, "Score >= 70")
    with k4:
        render_kpi_card("Drafts", generated_count, "Saved messages")
    with k5:
        render_kpi_card("Manually Sent", sent_count, f"{connected_count} connected")
    with k6:
        render_kpi_card("Follow-ups Due", len(due_follow_ups), f"{settings.linkedin_followup_interval_days}d interval")

    tabs = st.tabs(
        [
            "Professional Discovery",
            "Professional Profiles",
            "Message Assistant",
            "Networking Tracker",
        ]
    )

    # ------------------------------------------------------------------ Tab 1: Discovery
    with tabs[0]:
        st.subheader("Discover Publicly Available Professionals")
        d_col1, d_col2, d_col3 = st.columns([2, 1, 1])
        company_options = {c.name: c.id for c in companies.values()}
        with d_col1:
            selected_company_name = st.selectbox(
                "Target Company",
                options=list(company_options.keys()) if company_options else ["(No companies researched yet)"],
                key="lin_disc_company",
            )
        with d_col2:
            disc_mode = st.selectbox("Discovery Mode", ["live", "mock"], key="lin_disc_mode")
        with d_col3:
            if st.button("Run Public Discovery", key="lin_run_disc", disabled=not company_options):
                target_cid = company_options[selected_company_name]
                with session_scope() as session:
                    res = run_linkedin_discovery_pipeline(
                        session,
                        company_id=target_cid,
                        mode=disc_mode,  # type: ignore[arg-type]
                        settings=settings,
                    )
                if res.status == "completed":
                    st.success(
                        f"Discovery ({res.mode}) finished for {res.company_name}: "
                        f"{res.contacts_saved} new contacts, {res.links_created} opportunity links."
                    )
                    st.rerun()
                else:
                    st.warning(f"Discovery status: {res.status}. {'; '.join(res.errors)}")

        f1, f2, f3, f4 = st.columns(4)
        with f1:
            search_q = st.text_input("Search name, role, or notes", key="lin_search_q")
        with f2:
            filter_comp = st.selectbox("Filter Company", ["All"] + sorted(company_options.keys()), key="lin_filter_comp")
        with f3:
            filter_ver = st.selectbox(
                "Verification",
                ["All", "verified", "partially_verified", "needs_verification", "unverified"],
                key="lin_filter_ver",
            )
        with f4:
            sort_order = st.selectbox("Sort By", ["Relevance (High-Low)", "Name (A-Z)"], key="lin_sort")

        filtered_recs = []
        for r in recruiters:
            if filter_comp != "All" and (r.company_name or "") != filter_comp:
                continue
            if filter_ver != "All" and r.verification_status != filter_ver:
                continue
            if search_q.strip():
                hay = f"{r.name} {r.role} {r.company_name} {r.relevance_note}".lower()
                if search_q.strip().lower() not in hay:
                    continue
            filtered_recs.append(r)

        if sort_order == "Relevance (High-Low)":
            filtered_recs.sort(key=lambda x: relevance_by_rec[x.id].score, reverse=True)
        else:
            filtered_recs.sort(key=lambda x: (x.name or "").lower())

        if not filtered_recs:
            st.info("No professionals match the current filters. Run discovery above or in Recruiter Research.")
        else:
            rows = []
            for r in filtered_recs:
                rel = relevance_by_rec[r.id]
                rows.append(
                    {
                        "Name": r.name,
                        "Role": r.role or "Unspecified",
                        "Company": r.company_name,
                        "Relevance": f"{rel.score:.1f}",
                        "Confidence": rel.confidence,
                        "Verification": r.verification_status,
                        "Source": "Mock" if "Mock" in (r.source_note or "") else "Public Search",
                    }
                )
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------ Tab 2: Profiles
    with tabs[1]:
        st.subheader("Professional Profile & Evidence Inspection")
        if not recruiters:
            st.info("No professional contacts stored yet.")
        else:
            rec_labels = {f"{r.name} — {r.role or 'Role Unspecified'} ({r.company_name})": r.id for r in recruiters}
            chosen_label = st.selectbox("Select Professional", list(rec_labels.keys()), key="lin_prof_select")
            rec = rec_by_id[rec_labels[chosen_label]]
            rel = relevance_by_rec[rec.id]
            comp = companies.get(rec.company_id) if rec.company_id else None

            p1, p2 = st.columns([2, 1])
            with p1:
                st.markdown(f"**{rec.name}** — {rec.role or 'Role Unspecified'}")
                st.write(f"Company: **{comp.name if comp else rec.company_name}**")
                st.write(f"Verification: `{rec.verification_status}` | Relevance: **{rel.score:.1f}/100** ({rel.confidence})")
                st.caption(rel.explanation)
                if rel.missing_evidence:
                    st.warning("Missing evidence: " + " | ".join(rel.missing_evidence))
                if rec.public_profile_url and is_safe_http_url(rec.public_profile_url):
                    st.markdown(f"[Public Profile URL]({rec.public_profile_url})")
                if rec.source_url and is_safe_http_url(rec.source_url):
                    st.markdown(f"[Evidence Source URL]({rec.source_url})")
            with p2:
                st.write("**Factor Breakdown**")
                for k, v in rel.factor_scores.items():
                    st.progress(int(min(100, max(0, v))), text=f"{k.replace('_', ' ').title()}: {v:.0f}/100")

            rec_links = links_by_rec.get(rec.id, [])
            if rec_links:
                st.write("**Associated Opportunities**")
                for lnk in rec_links:
                    opp = opportunities.get(lnk.opportunity_id)
                    opp_title = opp.position if opp else lnk.opportunity_id
                    badge = "Confirmed Contact" if lnk.is_confirmed else "Potential Match"
                    st.write(
                        f"- {opp_title} — `{lnk.relationship_type}` ({badge}, "
                        f"Match {lnk.match_score:.1f}/100, {lnk.confidence_level})"
                    )

    # ------------------------------------------------------------------ Tab 3: Message Assistant
    with tabs[2]:
        st.subheader("Personalized LinkedIn Message Assistant")
        if not recruiters:
            st.info("Discover or add a professional contact first before generating messages.")
        else:
            rec_map = {f"{r.name} ({r.company_name})": r.id for r in recruiters}
            m_col1, m_col2 = st.columns(2)
            with m_col1:
                sel_rec_label = st.selectbox("Recipient Professional", list(rec_map.keys()), key="lin_msg_rec")
                sel_rec_id = rec_map[sel_rec_label]
                sel_rec = rec_by_id[sel_rec_id]
            with m_col2:
                sel_type = st.selectbox("Message Category", list(NETWORKING_CATEGORIES), key="lin_msg_type")

            company_opps = [
                o for o in opportunities.values()
                if sel_rec.company_id and o.company_id == sel_rec.company_id
            ]
            opp_map = {"(None — General Networking)": None}
            for o in company_opps:
                opp_map[f"{o.position} ({o.location})"] = o.id

            m_col3, m_col4 = st.columns(2)
            with m_col3:
                sel_opp_label = st.selectbox("Linked Opportunity (Optional)", list(opp_map.keys()), key="lin_msg_opp")
            with m_col4:
                custom_focus = st.text_input("Optional Focus Note", key="lin_msg_focus")

            use_mock_msg = st.checkbox("Use Mock Mode (offline deterministic template)", value=not bool(settings.nvidia_api_key), key="lin_msg_mock")
            if st.button("Generate & Save Draft", key="lin_gen_btn"):
                req = LinkedInMessageRequest(
                    recruiter_id=sel_rec_id,
                    company_id=sel_rec.company_id,
                    opportunity_id=opp_map[sel_opp_label],
                    message_type=sel_type,  # type: ignore[arg-type]
                    custom_focus=custom_focus,
                    use_llm=not use_mock_msg,
                )
                try:
                    with session_scope() as session:
                        rec_row, gen_msg = generate_and_save_networking_message(
                            session,
                            req,
                            settings=settings,
                            mock_mode=use_mock_msg,
                        )
                    st.success(
                        f"Draft saved ({rec_row.id}) — {gen_msg.char_count}/{gen_msg.max_chars} chars ({gen_msg.generation_mode})."
                    )
                    for warn in gen_msg.warnings:
                        st.warning(warn)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not generate draft: {exc}")

    # ------------------------------------------------------------------ Tab 4: Tracker
    with tabs[3]:
        st.subheader("Networking Tracker & Follow-up Assistant")
        t_col1, t_col2 = st.columns([3, 1])
        with t_col1:
            status_filter = st.selectbox("Filter Status", ["All"] + list(NETWORKING_STATUSES), key="lin_trk_status")
        with t_col2:
            if st.button("Check & Prepare Due Follow-ups", key="lin_check_fu"):
                with session_scope() as session:
                    fu_res = prepare_due_follow_ups(session, settings=settings, use_llm=False)
                st.info(f"Checked {fu_res.checked_count} eligible records; created {fu_res.created_drafts} follow-up draft(s).")
                if fu_res.created_drafts:
                    st.rerun()

        visible_records = [
            n for n in networking_records
            if status_filter == "All" or n.status == status_filter
        ]
        if not visible_records:
            st.info("No networking drafts or interactions recorded yet.")
        else:
            for item in visible_records:
                rec = rec_by_id.get(item.recruiter_id or "")
                rec_name = rec.name if rec else "Unknown Contact"
                tag = "[MOCK] " if item.is_mock else ""
                with st.expander(f"{tag}{rec_name} — {item.message_type} | {item.status} ({len(item.draft_content)} chars)"):
                    edited_text = st.text_area(
                        "Message Content (copy manually to LinkedIn)",
                        value=item.draft_content,
                        key=f"lin_edit_{item.id}",
                        height=120,
                    )
                    st.caption(
                        f"Approval: `{item.approval_status}` | Profile: {item.public_profile_url or 'N/A'} | Notes: {item.notes}"
                    )
                    b1, b2, b3, b4, b5, b6 = st.columns(6)
                    with b1:
                        if st.button("Save Edits", key=f"lin_save_{item.id}"):
                            with session_scope() as session:
                                update_networking_record(session, item.id, draft_content=edited_text)
                            st.success("Saved.")
                            st.rerun()
                    with b2:
                        if st.button("Approve", key=f"lin_app_{item.id}"):
                            with session_scope() as session:
                                approve_networking_record(session, item.id)
                            st.rerun()
                    with b3:
                        if st.button("Confirm Manually Sent", key=f"lin_sent_{item.id}"):
                            with session_scope() as session:
                                mark_manually_sent(
                                    session,
                                    item.id,
                                    followup_interval_days=settings.linkedin_followup_interval_days,
                                )
                            st.rerun()
                    with b4:
                        if st.button("Mark Connected", key=f"lin_conn_{item.id}"):
                            with session_scope() as session:
                                mark_connected(session, item.id)
                            st.rerun()
                    with b5:
                        if st.button("Mark Replied", key=f"lin_rep_{item.id}"):
                            with session_scope() as session:
                                mark_replied(session, item.id)
                            st.rerun()
                    with b6:
                        if st.button("Delete", key=f"lin_del_{item.id}"):
                            with session_scope() as session:
                                delete_networking_record(session, item.id)
                            st.rerun()
