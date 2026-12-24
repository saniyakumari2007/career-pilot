"""Career Market Intelligence dashboard page (Milestone 8)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.repositories.market_repo import (
    list_market_observations,
    list_market_reports,
)
from app.database.session import session_scope
from app.services.market_intelligence.analyzer import MarketIntelligenceEngine


def render() -> None:
    render_header(
        "Career Market Intelligence",
        "Evidence-backed internship market analysis, skill demand trends, weekly/monthly reports, and career recommendations.",
    )

    with session_scope() as session:
        engine = MarketIntelligenceEngine()
        summary = engine.analyze_market(session)
        recs = engine.generate_recommendations(session)
        reports = list_market_reports(session, limit=20)
        observations = list_market_observations(session, limit=200)

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Observations", summary.sample_size, summary.confidence)
    with k2:
        render_kpi_card("Top Skill", summary.top_skills[0][0] if summary.top_skills else "N/A", f"{summary.top_skills[0][1]} mentions" if summary.top_skills else "No data")
    with k3:
        render_kpi_card("Research / Gov", summary.research_and_gov_count, "Observed roles")
    with k4:
        render_kpi_card("Verified Stipend", summary.verified_stipend_count, "With stipend info")

    if not summary.is_sufficient_sample:
        st.warning(summary.sample_notice)
    else:
        st.info(summary.sample_notice)

    c_btn1, c_btn2, c_btn3 = st.columns(3)
    with c_btn1:
        if st.button("Sync Observations from Opportunities", key="mkt_sync"):
            with session_scope() as session:
                added = MarketIntelligenceEngine().sync_observations_from_opportunities(session)
            st.success(f"Synced {added} new market observation(s).")
            st.rerun()
    with c_btn2:
        if st.button("Generate Weekly Report", key="mkt_wk"):
            with session_scope() as session:
                rep = MarketIntelligenceEngine().generate_market_report(session, report_type="weekly")
            st.success(f"Saved weekly market report ({rep.period_label}).")
            st.rerun()
    with c_btn3:
        if st.button("Generate Monthly Report", key="mkt_mo"):
            with session_scope() as session:
                rep = MarketIntelligenceEngine().generate_market_report(session, report_type="monthly")
            st.success(f"Saved monthly market report ({rep.period_label}).")
            st.rerun()

    tabs = st.tabs(["Market Trends & Skills", "Recommendations", "Weekly & Monthly Reports", "Source Observations"])

    with tabs[0]:
        if summary.sample_size == 0:
            st.info("No market observations yet. Discover opportunities or click 'Sync Observations from Opportunities'.")
        else:
            col_l, col_r = st.columns(2)
            with col_l:
                st.write("**Top Requested Skills**")
                if summary.top_skills:
                    st.dataframe(
                        pd.DataFrame(summary.top_skills, columns=["Skill", "Mentions"]),
                        use_container_width=True,
                        hide_index=True,
                    )
                st.write("**Role Categories**")
                st.json(summary.role_categories)
            with col_r:
                st.write("**Locations**")
                st.json(summary.locations)
                st.write("**Durations**")
                st.json(summary.durations)

    with tabs[1]:
        st.subheader("Evidence-Backed Career Recommendations")
        for r in recs:
            with st.expander(f"[{r.priority.upper()}] {r.title} ({r.category})"):
                st.write(r.reasoning)
                st.caption("Evidence: " + " | ".join(r.evidence))

    with tabs[2]:
        if not reports:
            st.info("No weekly or monthly market reports generated yet.")
        else:
            for rep in reports:
                with st.expander(f"{rep.report_type.title()} Report — {rep.period_label} (n={rep.sample_size})"):
                    st.write(rep.summary_text)
                    st.json(rep.metrics)

    with tabs[3]:
        if not observations:
            st.info("No source observations recorded yet.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Date": o.observed_date.isoformat(),
                            "Company": o.company_name,
                            "Category": o.role_category,
                            "Location": o.location,
                            "Confidence": o.confidence,
                            "Source URL": o.source_url,
                        }
                        for o in observations
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
