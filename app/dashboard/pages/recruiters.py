"""Recruiter Database dashboard page — public contacts, verification, relevance & opportunity relationships."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from sqlalchemy import select

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import RECRUITER_CONTACT_STATUSES, Opportunity, RecruiterOpportunityLink
from app.database.repositories.company_repo import list_companies
from app.database.repositories.recruiter_repo import (
    list_recruiters,
    update_recruiter_contact_status,
)
from app.database.repositories.relationship_repo import cleanup_orphaned_company_links
from app.database.session import session_scope
from app.services.recruiter_research.pipeline import RecruiterResearchEngine
from app.services.relationship_mapping.pipeline import RelationshipMappingEngine
from app.utils.security import is_safe_http_url


def render() -> None:
    settings = get_settings()
    with session_scope() as session:
        cleanup_orphaned_company_links(session)
        all_recruiters = list_recruiters(session, limit=500)
        all_companies = list_companies(session, limit=500)
        all_links = list(session.scalars(select(RecruiterOpportunityLink)).all())
        all_opps = {o.id: o for o in session.scalars(select(Opportunity)).all()}

    links_by_rec: dict[str, list[RecruiterOpportunityLink]] = {}
    for lnk in all_links:
        links_by_rec.setdefault(lnk.recruiter_id, []).append(lnk)

    verified_count = sum(1 for r in all_recruiters if r.verification_status == "verified")
    confirmed_links_count = sum(1 for lnk in all_links if lnk.is_confirmed)
    potential_links_count = sum(1 for lnk in all_links if not lnk.is_confirmed)

    render_header(
        title="Recruiter Database",
        subtitle="Publicly discoverable hiring contacts, provenance verification, relevance scores, and confirmed vs. potential opportunity links.",
        badge_text="Milestone 3 Active",
        badge_kind="active",
    )

    k = st.columns(4)
    with k[0]:
        render_kpi_card("Recruiters Researched", len(all_recruiters), "Publicly sourced contacts")
    with k[1]:
        render_kpi_card("Verified Contacts", verified_count, "Official source confirmed")
    with k[2]:
        render_kpi_card("Confirmed Links", confirmed_links_count, "Explicit programme match")
    with k[3]:
        render_kpi_card("Potential Links", potential_links_count, "Role/domain inferred only")

    st.write("")
    st.info(
        "Compliance notice: CAREER PILOT only records publicly accessible information from permitted sources. "
        "It never scrapes LinkedIn, guesses email addresses, or sends automated outreach."
    )

    # Research & Mapping runner
    with st.expander("Research Recruiters & Map Opportunity Relationships", expanded=len(all_recruiters) == 0):
        live_ready = bool((settings.tavily_api_key or "").strip() and (settings.nvidia_api_key or "").strip())
        mode_choice = st.radio(
            "Research Mode",
            options=["Live Mode (Tavily + NVIDIA API)", "Mock Mode (Offline Test Fixtures)"],
            index=0 if live_ready else 1,
            horizontal=True,
            key="rec_mode_choice",
        )
        is_mock_mode = mode_choice.startswith("Mock")
        if not is_mock_mode and not live_ready:
            st.warning(
                "Live recruiter research requires `TAVILY_API_KEY` and `NVIDIA_API_KEY` in `.env`. "
                "Live mode fails explicitly without fabricating contacts."
            )

        company_options = {c.name: c.id for c in all_companies}
        selected_company_names = st.multiselect(
            "Target Researched Companies (leave empty to target all researched companies)",
            options=list(company_options.keys()),
        )
        force_refresh = st.checkbox("Force refresh within freshness window", value=False, key="rec_force_ref")

        b1, b2 = st.columns(2)
        if b1.button("Research Recruiters", type="primary", use_container_width=True):
            target_ids = [company_options[n] for n in selected_company_names] if selected_company_names else None
            if not all_companies:
                st.warning("No companies in database yet. Research companies first on the Company Intelligence page.")
            else:
                engine = RecruiterResearchEngine(settings=settings)
                mapper = RelationshipMappingEngine()
                try:
                    with st.spinner("Running recruiter research & relationship mapping..."):
                        with session_scope() as session:
                            res = engine.research_for_companies(
                                session,
                                company_ids=target_ids,
                                mode="mock" if is_mock_mode else "live",
                                force_refresh=force_refresh,
                            )
                            if not res.paused:
                                mapper.run_mapping(session, company_ids=target_ids)
                    if res.paused:
                        st.warning("System is paused. Resume from Overview or Settings first.")
                    elif res.errors and (res.recruiters_created + res.recruiters_updated) == 0:
                        st.error("Recruiter research failed: " + " | ".join(res.errors))
                    else:
                        st.success(
                            f"Completed ({res.mode}): created={res.recruiters_created}, "
                            f"updated={res.recruiters_updated}, duplicates_skipped={res.duplicates_skipped}, "
                            f"errors={len(res.errors)}."
                        )
                except Exception as exc:
                    st.error(f"Unexpected error: {exc}")
                st.rerun()

        if b2.button("Run Opportunity Relationship Mapping", use_container_width=True):
            mapper = RelationshipMappingEngine()
            try:
                with st.spinner("Mapping company recruiters to opportunities..."):
                    with session_scope() as session:
                        m_res = mapper.run_mapping(session)
                if m_res.paused:
                    st.warning("System is paused.")
                else:
                    st.success(
                        f"Mapping complete: backfilled_opps={m_res.opportunities_linked_to_companies}, "
                        f"links_created={m_res.links_created}, updated={m_res.links_updated}, "
                        f"unchanged={m_res.links_unchanged}."
                    )
            except Exception as exc:
                st.error(f"Mapping failed: {exc}")
            st.rerun()

    st.divider()

    # Filters & grouping
    f1, f2, f3, f4, f5 = st.columns([1.8, 1.2, 1.1, 1.1, 1.1])
    with f1:
        search_q = st.text_input("Search name, role, company", placeholder="e.g. Technical Recruiter, GenAI...")
    with f2:
        co_filter_name = st.selectbox("Company", ["All", *[c.name for c in all_companies]])
    with f3:
        ver_filter = st.selectbox(
            "Verification",
            ["All", "verified", "partially_verified", "needs_verification", "unverified"],
            key="rec_ver_filter",
        )
    with f4:
        contact_filter = st.selectbox("Contact Status", ["All", *RECRUITER_CONTACT_STATUSES])
    with f5:
        sort_choice = st.selectbox("Sort by", ["Relevance (High→Low)", "Name (A→Z)", "Newest"])

    f6, f7, f8 = st.columns([1.2, 1.2, 1.0])
    with f6:
        min_rel = st.slider("Minimum Relevance Score", 0, 100, 0, step=5)
    with f7:
        group_by_company = st.checkbox("Group details by company", value=True)
    with f8:
        page_size = st.selectbox("Per page", [10, 25, 50], index=0, key="rec_page_size")

    sort_map = {
        "Relevance (High→Low)": "relevance_desc",
        "Name (A→Z)": "name_asc",
        "Newest": "newest",
    }
    co_id_filter = next((c.id for c in all_companies if c.name == co_filter_name), None)

    with session_scope() as session:
        filtered = list_recruiters(
            session,
            search=search_q or None,
            company_id=co_id_filter,
            verification_status=ver_filter,
            contact_status=contact_filter,
            min_relevance_score=float(min_rel) if min_rel > 0 else None,
            sort_by=sort_map[sort_choice],  # type: ignore[arg-type]
            limit=500,
        )

    if not filtered:
        st.info("No recruiters match your filters. Run **Research Recruiters** above after researching companies.")
        return

    total_pages = max(1, (len(filtered) + int(page_size) - 1) // int(page_size))
    page_num = st.number_input("Page", min_value=1, max_value=total_pages, value=1, step=1, key="rec_page_num")
    start_idx = (int(page_num) - 1) * int(page_size)
    page_rows = filtered[start_idx : start_idx + int(page_size)]

    summary_df = pd.DataFrame(
        [
            {
                "Relevance": f"{r.relevance_score:.1f}",
                "Name": r.name,
                "Role": r.role or "Unknown",
                "Company": r.company_name or "Unknown",
                "Verification": r.verification_status,
                "Contact Status": r.contact_status,
                "Opportunity Links": len(links_by_rec.get(r.id, [])),
                "Confirmed Links": sum(1 for lnk in links_by_rec.get(r.id, []) if lnk.is_confirmed),
                "Researched": r.last_researched_at.strftime("%Y-%m-%d") if r.last_researched_at else "—",
            }
            for r in page_rows
        ]
    )
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

    st.subheader("Recruiter Profiles & Opportunity Relationships")

    def _render_recruiter_card(rec) -> None:
        rec_links = links_by_rec.get(rec.id, [])
        header = (
            f"[{rec.relevance_score:.1f}/100] {rec.name} — {rec.role or 'Unknown Role'} "
            f"@ {rec.company_name or 'Unknown'} | {rec.verification_status} | {len(rec_links)} link(s)"
        )
        with st.expander(header):
            left, right = st.columns([1.5, 1.0])
            with left:
                st.write(f"**Company:** {rec.company_name or 'Unknown'}")
                st.write(f"**Role:** {rec.role or 'Not specified'}")
                st.write(f"**Relevance Note:** {rec.relevance_note or '—'}")
                if rec.public_email:
                    st.write(f"**Published Public Email:** `{rec.public_email}`")
                if is_safe_http_url(rec.public_profile_url):
                    st.markdown(f"**Public Profile URL:** [{rec.public_profile_url}]({rec.public_profile_url})")
                if is_safe_http_url(rec.source_url):
                    st.markdown(f"**Source Evidence URL:** [{rec.source_url}]({rec.source_url})")
                if rec.research_notes:
                    st.caption(f"Verification / Research Notes: {rec.research_notes}")

            with right:
                new_status = st.selectbox(
                    "Contact Status",
                    options=list(RECRUITER_CONTACT_STATUSES),
                    index=RECRUITER_CONTACT_STATUSES.index(rec.contact_status)
                    if rec.contact_status in RECRUITER_CONTACT_STATUSES
                    else 0,
                    key=f"rec_status_{rec.id}",
                )
                if st.button("Save Contact Status", key=f"save_rec_{rec.id}", use_container_width=True):
                    with session_scope() as session:
                        update_recruiter_contact_status(session, rec.id, new_status)
                    st.rerun()

            if rec_links:
                st.markdown("**Mapped Internship Opportunities**")
                link_df = pd.DataFrame(
                    [
                        {
                            "Opportunity": all_opps[lnk.opportunity_id].position
                            if lnk.opportunity_id in all_opps
                            else lnk.opportunity_id,
                            "Match Type": lnk.relationship_type,
                            "Confirmation": "Confirmed Contact" if lnk.is_confirmed else "Potential Match",
                            "Confidence": lnk.confidence_level.title(),
                            "Match Score": f"{lnk.match_score:.1f}",
                            "Evidence": lnk.evidence_summary,
                        }
                        for lnk in sorted(rec_links, key=lambda x: x.match_score, reverse=True)
                    ]
                )
                st.dataframe(link_df, use_container_width=True, hide_index=True)

    if group_by_company:
        grouped: dict[str, list] = {}
        for r in page_rows:
            grouped.setdefault(r.company_name or "Unassigned Company", []).append(r)
        for comp_name, group_rows in grouped.items():
            st.markdown(f"#### {comp_name} ({len(group_rows)})")
            for rec in group_rows:
                _render_recruiter_card(rec)
    else:
        for rec in page_rows:
            _render_recruiter_card(rec)
