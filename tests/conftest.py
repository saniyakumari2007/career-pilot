"""Shared pytest fixtures providing isolated temporary SQLite databases."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config.settings import Settings
from app.database.session import dispose_engines, init_db


@pytest.fixture()
def temp_db_url(tmp_path: Path) -> str:
    db_file = tmp_path / "test_career_pilot.db"
    url = f"sqlite:///{db_file.as_posix()}"
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        logs_dir=tmp_path / "logs",
        database_url=url,
    )
    init_db(settings=settings, database_url=url)
    yield url
    dispose_engines()
