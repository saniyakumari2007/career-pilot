"""Shared UI cards, headers, badges, and milestone placeholder panels."""

from __future__ import annotations

import html

import streamlit as st


def render_header(title: str, subtitle: str, badge_text: str | None = None, badge_kind: str = "info") -> None:
    badge_html = ""
    if badge_text:
        safe_badge = html.escape(badge_text)
        badge_html = f'<span class="cp-badge cp-badge-{badge_kind}" style="float:right;">{safe_badge}</span>'
    st.markdown(
        f"""
        <div class="cp-hero">
            {badge_html}
            <p class="cp-hero-title">{html.escape(title)}</p>
            <p class="cp-hero-sub">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: int | str, hint: str = "") -> None:
    st.markdown(
        f"""
        <div class="cp-kpi">
            <div class="cp-kpi-label">{html.escape(label)}</div>
            <div class="cp-kpi-value">{html.escape(str(value))}</div>
            <div class="cp-kpi-hint">{html.escape(hint)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_milestone_panel(
    *,
    title: str,
    milestone: str,
    description: str,
    record_count: int,
    planned_capabilities: list[str],
    compliance_note: str | None = None,
) -> None:
    render_header(
        title=title,
        subtitle=description,
        badge_text=f"Scheduled for {milestone}",
        badge_kind="info",
    )

    c1, c2 = st.columns([1, 2])
    with c1:
        render_kpi_card("Recorded Entries", record_count, "Live database count")
    with c2:
        items_html = "".join(
            f"<li style='margin-bottom:0.25rem;'>{html.escape(item)}</li>"
            for item in planned_capabilities
        )
        st.markdown(
            f"""
            <div class="cp-panel">
                <h4>Planned Capabilities ({html.escape(milestone)})</h4>
                <ul style="margin:0.4rem 0 0 1.1rem; color:#334155; font-size:0.9rem;">
                    {items_html}
                </ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if compliance_note:
        st.info(compliance_note)
