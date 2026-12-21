"""Custom CSS styling tokens for a clean, modern SaaS dashboard aesthetic."""

from __future__ import annotations

import streamlit as st

DASHBOARD_CSS = """
<style>
    .block-container {
        padding-top: 1.75rem;
        padding-bottom: 2.5rem;
        max-width: 1280px;
    }

    /* Subtle top banner card */
    .cp-hero {
        background: linear-gradient(135deg, #FFFFFF 0%, #EFF6FF 100%);
        border: 1px solid #DBEAFE;
        border-radius: 14px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1.25rem;
    }
    .cp-hero-title {
        font-size: 1.55rem;
        font-weight: 700;
        color: #0F172A;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .cp-hero-sub {
        font-size: 0.92rem;
        color: #475569;
        margin: 0.25rem 0 0 0;
    }

    /* KPI metric cards */
    .cp-kpi {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1rem 1.15rem;
        height: 100%;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
    }
    .cp-kpi-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748B;
        margin-bottom: 0.35rem;
    }
    .cp-kpi-value {
        font-size: 1.7rem;
        font-weight: 700;
        color: #0F172A;
        line-height: 1.15;
    }
    .cp-kpi-hint {
        font-size: 0.78rem;
        color: #64748B;
        margin-top: 0.3rem;
    }

    /* Status pills */
    .cp-badge {
        display: inline-block;
        padding: 0.2rem 0.65rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        letter-spacing: 0.01em;
    }
    .cp-badge-active {
        background: #DCFCE7;
        color: #166534;
        border: 1px solid #BBF7D0;
    }
    .cp-badge-paused {
        background: #FEF3C7;
        color: #92400E;
        border: 1px solid #FDE68A;
    }
    .cp-badge-info {
        background: #DBEAFE;
        color: #1E40AF;
        border: 1px solid #BFDBFE;
    }
    .cp-badge-danger {
        background: #FEE2E2;
        color: #991B1B;
        border: 1px solid #FECACA;
    }

    /* Empty-state milestone card */
    .cp-panel {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1.35rem 1.5rem;
        margin-bottom: 1rem;
    }
    .cp-panel h4 {
        margin: 0 0 0.4rem 0;
        color: #0F172A;
        font-size: 1.05rem;
    }
    .cp-panel p {
        margin: 0;
        color: #475569;
        font-size: 0.92rem;
    }

    /* Sidebar branding */
    .cp-sidebar-brand {
        font-size: 1.12rem;
        font-weight: 800;
        color: #0F172A;
        letter-spacing: -0.02em;
        margin-bottom: 0.1rem;
    }
    .cp-sidebar-meta {
        font-size: 0.78rem;
        color: #64748B;
        margin-bottom: 0.75rem;
    }
</style>
"""


def inject_theme() -> None:
    """Apply shared CAREER PILOT dashboard styling."""
    st.markdown(DASHBOARD_CSS, unsafe_allow_html=True)
