"""Formatters for Daily, Weekly, and Monthly CAREER PILOT reports."""

from __future__ import annotations

from datetime import date


def format_daily_report(report_date: date, metrics: dict[str, int]) -> str:
    """Render the exact daily activity report format strictly from measured counts."""
    formatted_date = report_date.strftime("%d %B %Y")
    return "\n".join(
        [
            "CAREER PILOT — DAILY REPORT",
            "",
            f"Date: {formatted_date}",
            "",
            f"Internships discovered: {metrics['internships_discovered']}",
            f"Relevant opportunities: {metrics['relevant_opportunities']}",
            f"Companies researched: {metrics['companies_researched']}",
            f"Recruiters identified: {metrics['recruiters_identified']}",
            f"Email drafts created: {metrics['email_drafts_created']}",
            f"LinkedIn messages prepared: {metrics['linkedin_messages_prepared']}",
            f"Applications submitted: {metrics['applications_submitted']}",
            "",
            f"Agent executions: {metrics['agent_executions_count']}",
            f"Errors: {metrics['errors_count']}",
            "",
            f"Pending approvals: {metrics['pending_approvals']}",
        ]
    )


def format_weekly_report(
    week_start: date,
    week_end: date,
    metrics: dict[str, int],
    highlights: list[str],
) -> str:
    lines = [
        "# CAREER PILOT — WEEKLY SUMMARY",
        "",
        f"**Period:** {week_start.strftime('%d %B %Y')} – {week_end.strftime('%d %B %Y')}",
        "",
        "## Recorded Activity",
        f"- Internships discovered: **{metrics['internships_discovered']}**",
        f"- Relevant opportunities: **{metrics['relevant_opportunities']}**",
        f"- Companies researched: **{metrics['companies_researched']}**",
        f"- Recruiters identified: **{metrics['recruiters_identified']}**",
        f"- Email drafts created: **{metrics['email_drafts_created']}**",
        f"- LinkedIn messages prepared: **{metrics['linkedin_messages_prepared']}**",
        f"- Applications submitted: **{metrics['applications_submitted']}**",
        f"- Agent executions: **{metrics['agent_executions_count']}**",
        f"- Errors recorded: **{metrics['errors_count']}**",
        f"- Pending approvals (current): **{metrics['pending_approvals']}**",
    ]
    if highlights:
        lines.extend(["", "## Highlights"])
        lines.extend(f"- {item}" for item in highlights)
    else:
        lines.extend(
            [
                "",
                "## Highlights",
                "- No completed agent milestones recorded in this period yet.",
            ]
        )
    return "\n".join(lines)


def format_monthly_report(
    report_month: str,
    metrics: dict[str, int],
    verified_findings: list[str],
    predictions: list[str],
) -> str:
    lines = [
        "# CAREER PILOT — MONTHLY CAREER REPORT",
        "",
        f"**Month:** {report_month}",
        "",
        "## Recorded Activity Totals",
        f"- Internships discovered: **{metrics['internships_discovered']}**",
        f"- Relevant opportunities: **{metrics['relevant_opportunities']}**",
        f"- Companies researched: **{metrics['companies_researched']}**",
        f"- Recruiters identified: **{metrics['recruiters_identified']}**",
        f"- Email drafts created: **{metrics['email_drafts_created']}**",
        f"- LinkedIn messages prepared: **{metrics['linkedin_messages_prepared']}**",
        f"- Applications submitted: **{metrics['applications_submitted']}**",
        f"- Agent executions: **{metrics['agent_executions_count']}**",
        f"- Errors recorded: **{metrics['errors_count']}**",
        f"- Pending approvals (current): **{metrics['pending_approvals']}**",
        "",
        "## Verified Findings",
    ]
    if verified_findings:
        lines.extend(f"- [Verified] {item}" for item in verified_findings)
    else:
        lines.append("- No verified market intelligence entries recorded for this month yet.")

    lines.extend(["", "## Predictions & Forward Outlook"])
    if predictions:
        lines.extend(f"- [Prediction] {item}" for item in predictions)
    else:
        lines.append("- No forward predictions recorded yet (Market Intelligence Agent launches in M7).")
    return "\n".join(lines)
