"""Interview Preparation page (planned for Milestone 7)."""

from __future__ import annotations

from app.dashboard.components.ui import render_milestone_panel


def render() -> None:
    render_milestone_panel(
        title="Interview Preparation",
        milestone="Milestone 7",
        description="JD-grounded technical prep, mock interviews, answer evaluation, and weak-area tracking.",
        record_count=0,
        planned_capabilities=[
            "Trigger automatically when an application moves to Assessment or Interview status.",
            "Generate role-specific Python, DSA, GenAI, LLM, RAG, and project-deep-dive questions.",
            "Evaluate mock interview answers and persist weak-area revision notes.",
        ],
    )
