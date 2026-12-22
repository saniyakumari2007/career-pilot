"""Company Intelligence dashboard page — research runner, scoring breakdown, linked opportunities & history."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from sqlalchemy import select

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import (
    INTERNSHIP_AVAILABILITY_STATUSES,
    ORGANIZATION_CATEGORIES,
    Opportunity,
)
from app.database.repositories.company_repo import list_companies
from app.database.repositories.company_research_repo import get_history_by_company
from app.database.session import session_scope
from app.services.company_intelligence.pipeline import CompanyIntelligenceEngine
from app.services.company_scoring.pipeline import CompanyScoringPipeline
from app.utils.security import is_safe_http_url


def render() -> None:
    settings = get_settings()
    with session_scope() as session:
        all_companies = list_companies(session, limit=500)
        linked_opp_counts: dict[str, int] = {}
        all_opps = list(
            session.scalars(
                select(Opportunity).where(Opportunity.company_id.is_not(None))
            ).all()
        )
        for opp in all_opps:
            if opp.company_id:
                linked_opp_counts[opp.company_id] = linked_opp_counts.get(opp.company_id, 0) + 1

    verified_count = sum(1 for c in all_companies if c.verification_status == "verified")
    with_internships_count = sum(
        1 for c in all_companies if c.internship_availability == "confirmed_available"
    )
    high_priority_count = sum(1 for c in all_companies if c.company_priority_score >= 70.0)

    render_header(
        title="Company Intelligence",
        subtitle="Verified organization profiles, AI/ML research depth, pure suitability scoring, evidence confidence, and research history.",
        badge_text="Milestone 3 Active",
        badge_kind="active",
    )

    k = st.columns(4)
    with k[0]:
        render_kpi_card("Companies Researched", len(all_companies), "Stored in database")
    with k[1]:
        render_kpi_card("Verified", verified_count, "Official website & careers")
    with k[2]:
        render_kpi_card("Confirmed Internships", with_internships_count, "Explicit availability")
    with k[3]:
        render_kpi_card("High Priority (>=70)", high_priority_count, "Pure suitability score")

    st.write("")

    # Research & scoring controls
    with st.expander("Research & Score Companies", expanded=len(all_companies) == 0):
        live_ready = bool((settings.tavily_api_key or "").strip() and (settings.nvidia_api_key or "").strip())
        mode_choice = st.radio(
            "Research Mode",
            options=["Live Mode (Tavily + NVIDIA API)", "Mock Mode (Offline Test Fixtures)"],
            index=0 if live_ready else 1,
            horizontal=True,
            key="cmp_mode_choice",
        )
        is_mock_mode = mode_choice.startswith("Mock")
        if not is_mock_mode and not live_ready:
            st.warning(
                "Live company research requires `TAVILY_API_KEY` and `NVIDIA_API_KEY` in `.env`. "
                "Live mode fails explicitly without fabricating company profiles."
            )
        elif is_mock_mode:
            st.info(
                "Mock mode uses clearly labeled `[MOCK TEST DATA]` fixtures on `example.test` domains "
                "for offline verification only."
            )

        targets_input = st.text_area(
            "Target Organizations (one per line; leave blank in Mock Mode to run default fixtures)",
            value="",
            placeholder="e.g.\nSarvam AI\nDRDO CAIR\nIIT Delhi",
            height=85,
        )
        force_refresh = st.checkbox("Force refresh even if within freshness window", value=False)

        b1, b2 = st.columns([1, 1])
        if b1.button("Research Companies", type="primary", use_container_width=True):
            names = [line.strip() for line in targets_input.splitlines() if line.strip()]
            engine = CompanyIntelligenceEngine(settings=settings)
            scorer = CompanyScoringPipeline(settings=settings)
            try:
                with st.spinner("Running company intelligence & deterministic scoring..."):
                    with session_scope() as session:
                        res = engine.research_companies(
                            session,
                            company_names=names or None,
                            mode="mock" if is_mock_mode else "live",
                            force_refresh=force_refresh,
                        )
                        if res.company_ids and not res.paused:
                            scorer.score_companies(session, res.company_ids)
                if res.paused:
                    st.warning("System is paused. Resume from Overview or Settings first.")
                elif res.errors and (res.companies_created + res.companies_updated) == 0:
                    st.error("Research failed: " + " | ".join(res.errors))
                else:
                    st.success(
                        f"Completed ({res.mode}): created={res.companies_created}, "
                        f"updated={res.companies_updated}, skipped_fresh={res.companies_skipped_fresh}, "
                        f"linked_opps={res.opportunities_linked}, errors={len(res.errors)}."
                    )
                    if res.errors:
                        st.warning("Partial errors: " + " | ".join(res.errors))
            except Exception as exc:
                st.error(f"Unexpected error during company research: {exc}")
            st.rerun()

        if b2.button("Recalculate All Scores", use_container_width=True):
            scorer = CompanyScoringPipeline(settings=settings)
            try:
                with st.spinner("Recalculating deterministic company scores..."):
                    with session_scope() as session:
                        s_res = scorer.score_companies(session, force_recalculate=True)
                if s_res.paused:
                    st.warning("System is paused.")
                else:
                    st.success(
                        f"Scored {s_res.companies_evaluated} company(s): "
                        f"updated={s_res.companies_updated}, errors={s_res.companies_failed}."
                    )
            except Exception as exc:
                st.error(f"Scoring failed: {exc}")
            st.rerun()

    st.divider()

    # Filters & sorting
    f1, f2, f3, f4, f5 = st.columns([1.8, 1.1, 1.1, 1.2, 1.1])
    with f1:
        search_q = st.text_input("Search company, domain, AI/ML work", placeholder="e.g. RAG, Noida, DRDO...")
    with f2:
        cat_filter = st.selectbox("Category", ["All", *ORGANIZATION_CATEGORIES])
    with f3:
        ver_filter = st.selectbox(
            "Verification",
            ["All", "verified", "partially_verified", "needs_verification", "unverified"],
        )
    with f4:
        avail_filter = st.selectbox("Internships", ["All", *INTERNSHIP_AVAILABILITY_STATUSES])
    with f5:
        sort_choice = st.selectbox(
            "Sort by",
            ["Priority Score (High→Low)", "Name (A→Z)", "Recently Researched"],
        )

    f6, f7, f8 = st.columns([1.2, 1.2, 1.0])
    with f6:
        loc_filter = st.text_input("Location filter", placeholder="e.g. Noida, Delhi NCR")
    with f7:
        min_score = st.slider("Minimum Priority Score", 0, 100, 0, step=5)
    with f8:
        page_size = st.selectbox("Per page", [10, 25, 50], index=0)

    sort_map = {
        "Priority Score (High→Low)": "score_desc",
        "Name (A→Z)": "name_asc",
        "Recently Researched": "recently_researched",
    }

    with session_scope() as session:
        filtered_all = list_companies(
            session,
            search=search_q or None,
            organization_category=cat_filter,
            verification_status=ver_filter,
            location=loc_filter or None,
            internship_availability=avail_filter,
            min_priority_score=float(min_score) if min_score > 0 else None,
            sort_by=sort_map[sort_choice],  # type: ignore[arg-type]
            limit=500,
        )

    if not filtered_all:
        st.info("No companies match your filters. Use **Research & Score Companies** above to populate verified records.")
        return

    total_pages = max(1, (len(filtered_all) + int(page_size) - 1) // int(page_size))
    page_num = st.number_input("Page", min_value=1, max_value=total_pages, value=1, step=1)
    start_idx = (int(page_num) - 1) * int(page_size)
    page_rows = filtered_all[start_idx : start_idx + int(page_size)]

    summary_df = pd.DataFrame(
        [
            {
                "Priority": f"{c.company_priority_score:.1f}",
                "Confidence": str((c.company_score_breakdown or {}).get("confidence_level", "—")),
                "Company": c.name,
                "Category": c.organization_category,
                "Locations": ", ".join(c.locations or []) or c.headquarters_location or "Unknown",
                "Internships": c.internship_availability,
                "Linked Opps": linked_opp_counts.get(c.id, 0),
                "Verification": c.verification_status,
                "Research": c.research_status,
                "Researched": c.last_researched_at.strftime("%Y-%m-%d") if c.last_researched_at else "Never",
            }
            for c in page_rows
        ]
    )
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

    st.subheader("Company Details, Score Breakdown & History")
    for comp in page_rows:
        bd = comp.company_score_breakdown or {}
        conf_lvl = bd.get("confidence_level", "not_scored")
        cov_pct = bd.get("evidence_coverage_pct")
        cov_str = f"{cov_pct:.0f}% coverage" if isinstance(cov_pct, (int, float)) else "unscored"
        header = (
            f"[{comp.company_priority_score:.1f}/100 | conf: {conf_lvl} ({cov_str})] "
            f"{comp.name} ({comp.organization_category}) · {comp.verification_status}"
        )
        with st.expander(header):
            left, right = st.columns([1.5, 1.1])
            with left:
                st.write(f"**Primary Products:** {comp.primary_products or 'Not recorded'}")
                st.write(f"**AI / ML Activities:** {comp.ai_ml_activities or 'Not recorded'}")
                st.write(f"**Research Activities:** {comp.research_activities or 'Not recorded'}")
                if comp.technical_domains:
                    st.write("**Technical Domains:** " + ", ".join(comp.technical_domains))
                if comp.relevant_departments:
                    st.write("**Relevant Departments:** " + ", ".join(comp.relevant_departments))
                st.write(
                    f"**Locations:** {', '.join(comp.locations or []) or 'Unknown'} "
                    f"(HQ: {comp.headquarters_location or 'Unknown'})"
                )
                st.write(
                    f"**Internship Availability:** `{comp.internship_availability}` — "
                    f"{comp.internship_information or 'No details recorded.'}"
                )
                if is_safe_http_url(comp.website_url):
                    st.markdown(f"**Official Website:** [{comp.website_url}]({comp.website_url})")
                if is_safe_http_url(comp.careers_url):
                    st.markdown(f"**Careers Page:** [{comp.careers_url}]({comp.careers_url})")
                if comp.source_urls:
                    st.caption("Sources: " + " | ".join(comp.source_urls[:5]))

            with right:
                st.markdown("**Score Explanation & Factor Breakdown**")
                st.write(comp.company_score_explanation or "Not scored yet.")
                if bd:
                    factor_keys = [
                        "technical_relevance",
                        "internship_track_record",
                        "academic_alignment",
                        "location_suitability",
                        "compensation_and_paid_potential",
                        "career_growth_potential",
                        "source_and_research_recency",
                    ]
                    factor_view = {k: bd.get(k) for k in factor_keys if k in bd}
                    st.json(factor_view)
                    if bd.get("missing_factors"):
                        st.caption("Missing factors: " + ", ".join(bd["missing_factors"]))

                # Refresh single company
                r_col1, r_col2 = st.columns(2)
                if r_col1.button("Refresh Research", key=f"ref_cmp_{comp.id}", use_container_width=True):
                    run_mode = "mock" if comp.verification_status == "unverified" or "example.test" in (comp.domain or "") else "live"
                    with session_scope() as session:
                        res = CompanyIntelligenceEngine(settings=settings).research_companies(
                            session, [comp.name], mode=run_mode, force_refresh=True
                        )
                        if res.company_ids and not res.paused:
                            CompanyScoringPipeline(settings=settings).score_companies(session, res.company_ids, force_recalculate=True)
                    st.rerun()
                if r_col2.button("Rescore", key=f"scr_cmp_{comp.id}", use_container_width=True):
                    with session_scope() as session:
                        CompanyScoringPipeline(settings=settings).score_companies(
                            session, [comp.id], force_recalculate=True
                        )
                    st.rerun()

            with session_scope() as session:
                comp_opps = list(
                    session.scalars(
                        select(Opportunity).where(Opportunity.company_id == comp.id)
                    ).all()
                )
                hist_rows = get_history_by_company(session, comp.id, limit=10)

            if comp_opps:
                st.markdown("**Linked Internship Opportunities**")
                opp_df = pd.DataFrame(
                    [
                        {
                            "Position": o.position,
                            "Fit Score": f"{o.relevance_score:.1f}",
                            "Eligibility": o.eligibility_status,
                            "Deadline": o.deadline.isoformat() if o.deadline else "Unknown",
                            "Status": o.application_status,
                        }
                        for o in comp_opps
                    ]
                )
                st.dataframe(opp_df, use_container_width=True, hide_index=True)

            if hist_rows:
                st.markdown("**Research History**")
                hist_df = pd.DataFrame(
                    [
                        {
                            "Date (UTC)": h.researched_at.strftime("%Y-%m-%d %H:%M"),
                            "Type": h.research_type,
                            "Status": h.research_status,
                            "Verification": h.verification_status,
                            "Summary": h.findings_summary[:160],
                        }
                        for h in hist_rows
                    ]
                )
                st.dataframe(hist_df, use_container_width=True, hide_index=True)
