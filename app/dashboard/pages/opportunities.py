"""Internship Opportunities page — live discovery runner, filtering, scoring & verification views."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import APPLICATION_STATUSES
from app.database.repositories.opportunity_repo import (
    delete_opportunity,
    list_opportunities,
    update_opportunity_status,
)
from app.database.repositories.profile_repo import get_profile
from app.database.session import session_scope
from app.services.discovery.freshness import assess_freshness
from app.services.discovery.pipeline import (
    InternshipDiscoveryEngine,
    build_default_discovery_queries,
)
from app.utils.security import is_safe_http_url


def _freshness_label(status: str) -> str:
    return {
        "active": "Active",
        "expiring_soon": "Expiring Soon",
        "expired": "Expired",
        "stale": "Stale",
        "unknown_deadline": "Deadline Unknown",
    }.get(status, status)


def render() -> None:
    settings = get_settings()
    with session_scope() as session:
        profile = get_profile(session)
        all_rows = list_opportunities(session, limit=500)

    freshness_map = {
        row.id: assess_freshness(
            deadline=row.deadline,
            last_checked_at=row.updated_at or row.discovered_at,
            stale_after_days=settings.discovery_stale_days,
            expiring_soon_days=settings.discovery_expiring_soon_days,
        )
        for row in all_rows
    }

    relevant_count = sum(1 for r in all_rows if r.relevance_score >= 60.0)
    eligible_count = sum(1 for r in all_rows if r.eligibility_status == "eligible")
    needs_ver_count = sum(1 for r in all_rows if r.verification_status in ("needs_verification", "unverified"))
    urgent_or_expired = sum(1 for f in freshness_map.values() if f.status in ("expiring_soon", "expired"))

    render_header(
        title="Internship Opportunities",
        subtitle="Tavily source discovery, NVIDIA structured extraction, conservative eligibility checking, and weighted scoring.",
        badge_text="Milestone 2 Active",
        badge_kind="active",
    )

    k = st.columns(5)
    with k[0]:
        render_kpi_card("Total", len(all_rows), "Unique records")
    with k[1]:
        render_kpi_card("Relevant", relevant_count, "Score >= 60")
    with k[2]:
        render_kpi_card("Eligible", eligible_count, "Explicitly matched")
    with k[3]:
        render_kpi_card("Needs Review", needs_ver_count, "Unverified / partial")
    with k[4]:
        render_kpi_card("Urgent / Expired", urgent_or_expired, "Deadline watch")

    st.write("")

    # Discovery runner panel
    with st.expander("Run Internship Discovery", expanded=len(all_rows) == 0):
        live_ready = bool((settings.tavily_api_key or "").strip() and (settings.nvidia_api_key or "").strip())
        mode_choice = st.radio(
            "Discovery Mode",
            options=["Live Mode (Tavily + NVIDIA API)", "Mock Mode (Offline Test Fixtures)"],
            index=0 if live_ready else 1,
            horizontal=True,
        )
        is_mock_mode = mode_choice.startswith("Mock")
        if not is_mock_mode and not live_ready:
            st.warning(
                "Live discovery requires `TAVILY_API_KEY` and `NVIDIA_API_KEY` in `.env`. "
                "Live mode will fail explicitly without fabricating results."
            )
        elif is_mock_mode:
            st.info(
                "Mock mode inserts clearly labeled `[MOCK TEST DATA]` fixture records on `example.test` domains "
                "for offline testing only. No paid APIs are called."
            )

        default_queries = build_default_discovery_queries(
            {
                "target_window": profile.target_window,
                "primary_interests": profile.primary_interests,
            }
        )
        query_text = st.text_area(
            "Search Queries (one per line, used in Live Mode)",
            value="\n".join(default_queries),
            height=95,
        )
        max_per_q = st.slider("Max results per query", min_value=1, max_value=10, value=5)

        if st.button("Start Discovery Run", type="primary"):
            queries = [line.strip() for line in query_text.splitlines() if line.strip()]
            engine = InternshipDiscoveryEngine(settings=settings)
            with st.spinner("Running discovery pipeline..."):
                with session_scope() as session:
                    run_result = engine.run(
                        session,
                        queries=queries,
                        mode="mock" if is_mock_mode else "live",
                        max_results_per_query=max_per_q,
                    )

            if run_result.paused:
                st.warning("System is paused. Resume from Overview or Settings to run discovery.")
            elif run_result.errors and run_result.opportunities_saved == 0:
                st.error("Discovery failed: " + " | ".join(run_result.errors))
            else:
                st.success(
                    f"Completed ({run_result.mode} mode): "
                    f"{run_result.opportunities_saved} saved, "
                    f"{run_result.duplicates_skipped} duplicate(s) skipped, "
                    f"{run_result.expired_flagged} expired flagged, "
                    f"{len(run_result.errors)} error(s)."
                )
                if run_result.errors:
                    st.warning("Partial errors: " + " | ".join(run_result.errors))
            st.rerun()

    st.divider()

    # Filters & sorting
    f1, f2, f3, f4, f5 = st.columns([1.8, 1.1, 1.1, 1, 1])
    with f1:
        search_query = st.text_input("Search company, role, location", placeholder="e.g. Noida, RAG, GenAI...")
    with f2:
        ver_filter = st.selectbox(
            "Verification",
            ["All", "verified", "partially_verified", "needs_verification", "unverified"],
        )
    with f3:
        elig_filter = st.selectbox(
            "Eligibility",
            ["All", "eligible", "needs_verification", "ineligible"],
        )
    with f4:
        mode_filter = st.selectbox("Work Mode", ["All", "Remote", "Hybrid", "Onsite", "Unknown"])
    with f5:
        sort_label = st.selectbox("Sort by", ["Relevance (High→Low)", "Deadline (Soonest)", "Newest"])

    f6, f7, f8 = st.columns([1.2, 1.2, 1.6])
    with f6:
        status_filter = st.selectbox("Application Status", ["All", *APPLICATION_STATUSES])
    with f7:
        min_score = st.slider("Minimum Score", 0, 100, 0, step=5)
    with f8:
        paid_only = st.checkbox("Paid only", value=False)

    sort_map = {
        "Relevance (High→Low)": "score_desc",
        "Deadline (Soonest)": "deadline_asc",
        "Newest": "newest",
    }

    with session_scope() as session:
        rows = list_opportunities(
            session,
            search=search_query or None,
            verification_status=ver_filter,
            eligibility_status=elig_filter,
            application_status=status_filter,
            work_mode=mode_filter,
            paid_only=paid_only,
            min_score=float(min_score),
            sort_by=sort_map[sort_label],  # type: ignore[arg-type]
            limit=200,
        )

    if not rows:
        st.info("No opportunities match your current filters. Run discovery above to populate records.")
        return

    summary_df = pd.DataFrame(
        [
            {
                "Score": f"{r.relevance_score:.1f}",
                "Company": r.company_name,
                "Position": r.position,
                "Location": r.location,
                "Mode": r.work_mode,
                "Duration": r.duration,
                "Stipend": r.stipend,
                "Deadline": r.deadline.isoformat() if r.deadline else "Unknown",
                "Freshness": _freshness_label(
                    assess_freshness(
                        deadline=r.deadline,
                        last_checked_at=r.updated_at or r.discovered_at,
                        stale_after_days=settings.discovery_stale_days,
                        expiring_soon_days=settings.discovery_expiring_soon_days,
                    ).status
                ),
                "Eligibility": r.eligibility_status,
                "Verification": r.verification_status,
                "Status": r.application_status,
            }
            for r in rows
        ]
    )
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

    st.subheader("Opportunity Details & Verification")
    for row in rows:
        fresh = assess_freshness(
            deadline=row.deadline,
            last_checked_at=row.updated_at or row.discovered_at,
            stale_after_days=settings.discovery_stale_days,
            expiring_soon_days=settings.discovery_expiring_soon_days,
        )
        header = (
            f"[{row.relevance_score:.1f}/100] {row.company_name} — {row.position} "
            f"| {row.verification_status} | {row.eligibility_status} | {_freshness_label(fresh.status)}"
        )
        with st.expander(header):
            c_left, c_right = st.columns([1.6, 1.0])
            with c_left:
                st.write(row.description or "No description extracted.")
                if row.required_skills:
                    st.write("**Extracted Skills:** " + ", ".join(row.required_skills))
                st.write(f"**Duration:** {row.duration} | **Stipend:** {row.stipend} | **Location:** {row.location} ({row.work_mode})")
                st.write(f"**Deadline:** {row.deadline.isoformat() if row.deadline else 'Unknown'} — {fresh.note}")
                if row.eligibility_text:
                    st.write(f"**Source Eligibility Text:** {row.eligibility_text}")
                if is_safe_http_url(row.source_url):
                    st.markdown(f"**Original Source URL:** [{row.source_url}]({row.source_url})")
                if is_safe_http_url(row.official_apply_url):
                    st.markdown(f"**Application URL:** [{row.official_apply_url}]({row.official_apply_url})")
                if row.uncertainty_notes:
                    st.caption(f"Verification / Uncertainty Notes: {row.uncertainty_notes}")

            with c_right:
                st.markdown("**Score Breakdown**")
                if row.score_breakdown:
                    st.json(row.score_breakdown)
                new_status = st.selectbox(
                    "Application Status",
                    options=list(APPLICATION_STATUSES),
                    index=APPLICATION_STATUSES.index(row.application_status)
                    if row.application_status in APPLICATION_STATUSES
                    else 0,
                    key=f"opp_status_{row.id}",
                )
                b1, b2 = st.columns(2)
                if b1.button("Save Status", key=f"save_opp_{row.id}", use_container_width=True):
                    with session_scope() as session:
                        update_opportunity_status(session, row.id, new_status)
                    st.rerun()
                if b2.button("Delete", key=f"del_opp_{row.id}", use_container_width=True):
                    with session_scope() as session:
                        delete_opportunity(session, row.id)
                    st.rerun()
