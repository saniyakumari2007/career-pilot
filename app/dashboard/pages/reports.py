"""Reports — Daily, Weekly, and Monthly summaries computed strictly from real DB events."""

from __future__ import annotations

import streamlit as st

from app.dashboard.components.ui import render_header
from app.database.repositories.activity_repo import (
    list_daily_logs,
    list_monthly_reports,
    list_weekly_reports,
)
from app.database.session import session_scope
from app.logging_system.activity_logger import ActivityLogger


def render() -> None:
    render_header(
        title="Reports",
        subtitle="Daily activity reports, weekly summaries, and monthly career reports generated from real recorded events.",
        badge_text="Persisted History",
        badge_kind="active",
    )

    c1, c2, c3 = st.columns(3)
    logger = ActivityLogger()
    with c1:
        selected_date = st.date_input("Daily report date", value=logger.today_local())
        if st.button("Generate Daily Report", use_container_width=True, type="primary"):
            with session_scope() as session:
                report = logger.generate_daily_report(session, target_date=selected_date)
                logger.log_action(
                    session,
                    agent_name="reporting",
                    task_description=f"Generated daily report for {selected_date.isoformat()}",
                    output_summary=f"Executions={report.agent_executions_count}, Errors={report.errors_count}",
                )
            st.success(f"Saved daily report for {selected_date.isoformat()}.")
    with c2:
        st.write("")
        st.write("")
        if st.button("Generate Weekly Summary", use_container_width=True):
            with session_scope() as session:
                wk = logger.generate_weekly_report(session, anchor_date=selected_date)
                logger.log_action(
                    session,
                    agent_name="reporting",
                    task_description=f"Generated weekly report {wk.week_start} to {wk.week_end}",
                    output_summary="Persisted weekly summary from recorded events",
                )
            st.success("Weekly summary saved.")
    with c3:
        st.write("")
        st.write("")
        if st.button("Generate Monthly Report", use_container_width=True):
            with session_scope() as session:
                mo = logger.generate_monthly_report(
                    session, year=selected_date.year, month=selected_date.month
                )
                logger.log_action(
                    session,
                    agent_name="reporting",
                    task_description=f"Generated monthly report for {mo.report_month}",
                    output_summary="Persisted monthly report from recorded events",
                )
            st.success("Monthly report saved.")

    st.divider()
    t_daily, t_weekly, t_monthly = st.tabs(["Daily Reports", "Weekly Summaries", "Monthly Reports"])

    with t_daily:
        with session_scope() as session:
            daily_rows = list_daily_logs(session, limit=30)
        if not daily_rows:
            st.info("No daily reports generated yet. Click **Generate Daily Report** above.")
        else:
            for row in daily_rows:
                with st.expander(
                    f"{row.report_date.strftime('%d %B %Y')} — "
                    f"Opportunities: {row.internships_discovered} | "
                    f"Executions: {row.agent_executions_count} | Errors: {row.errors_count}"
                ):
                    st.code(row.report_markdown, language="text")

    with t_weekly:
        with session_scope() as session:
            weekly_rows = list_weekly_reports(session, limit=20)
        if not weekly_rows:
            st.info("No weekly summaries generated yet.")
        else:
            for row in weekly_rows:
                with st.expander(f"{row.week_start.isoformat()} to {row.week_end.isoformat()}"):
                    st.markdown(row.report_markdown)

    with t_monthly:
        with session_scope() as session:
            monthly_rows = list_monthly_reports(session, limit=12)
        if not monthly_rows:
            st.info("No monthly reports generated yet.")
        else:
            for row in monthly_rows:
                with st.expander(f"Month: {row.report_month}"):
                    st.markdown(row.report_markdown)
