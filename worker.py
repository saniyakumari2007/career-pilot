"""Standalone background worker process running APScheduler independently of Streamlit."""

from __future__ import annotations

import signal
import sys
import time

from app.config.settings import get_settings
from app.database.session import init_db
from app.logging_system.app_logger import get_app_logger
from app.services.scheduler_service import get_scheduler_singleton


def run_worker(*, poll_interval: float = 1.0, max_seconds: float | None = None) -> int:
    settings = get_settings()
    logger = get_app_logger("career_pilot.worker")
    init_db(settings)

    sched = get_scheduler_singleton(settings)
    started = sched.start()
    logger.info("Worker started=%s tz=%s", started, settings.app_timezone)

    stop_requested = False

    def _handle_signal(signum: int, _frame: object) -> None:
        nonlocal stop_requested
        logger.info("Worker received signal %s; shutting down cleanly.", signum)
        stop_requested = True

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    start_ts = time.monotonic()
    try:
        while not stop_requested:
            if max_seconds is not None and (time.monotonic() - start_ts) >= max_seconds:
                break
            time.sleep(poll_interval)
    finally:
        sched.stop()
        logger.info("Worker stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_worker())
