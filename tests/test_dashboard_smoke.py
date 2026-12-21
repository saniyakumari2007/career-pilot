"""Smoke tests ensuring every Streamlit page renders without runtime exceptions."""

from __future__ import annotations

import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_overview_renders_cleanly() -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    at = AppTest.from_file(str(PROJECT_ROOT / "app" / "dashboard" / "main.py"), default_timeout=15)
    at.run()
    assert not at.exception, f"Dashboard raised exception: {at.exception}"


def test_opportunities_page_renders_cleanly() -> None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    def _run_page() -> None:
        from app.dashboard.pages.opportunities import render
        from app.database.session import init_db

        init_db()
        render()

    at = AppTest.from_function(_run_page, default_timeout=15)
    at.run()
    assert not at.exception, f"Opportunities page raised exception: {at.exception}"
