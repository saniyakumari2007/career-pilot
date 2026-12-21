"""Unified CLI & application entry point for CAREER PILOT."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from app.config.settings import PROJECT_ROOT, get_settings
from app.database.repositories.overview_repo import get_dashboard_metrics
from app.database.session import init_db, session_scope
from app.logging_system.activity_logger import ActivityLogger
from app.logging_system.app_logger import get_app_logger


def cmd_init_db() -> int:
    settings = get_settings()
    tables = init_db(settings)
    logger = get_app_logger()
    with session_scope() as session:
        ActivityLogger().log_action(
            session,
            agent_name="system",
            task_description="Initialize database schema and seed default profile",
            execution_status="success",
            output_summary=f"Verified {len(tables)} tables in {settings.database_url}",
        )
    logger.info("Database initialized with %d tables.", len(tables))
    print(f"Database ready ({len(tables)} tables): {', '.join(tables)}")
    return 0


def cmd_status() -> int:
    settings = get_settings()
    init_db(settings)
    with session_scope() as session:
        metrics = get_dashboard_metrics(session)
    print("CAREER PILOT — SYSTEM STATUS")
    print(f"Environment: {settings.app_env}")
    print(f"Database: {settings.safe_summary()['database_backend']} ({settings.safe_summary()['database_target']})")
    print(f"System Paused: {metrics['system_paused']}")
    print(f"Outbound Actions Enabled: {settings.outbound_actions_enabled}")
    print(f"Opportunities: {metrics['total_opportunities']} (Relevant: {metrics['relevant_opportunities']})")
    print(f"Companies: {metrics['companies_researched']} | Recruiters: {metrics['recruiters_researched']}")
    print(f"Applications Submitted: {metrics['applications_submitted']} | Pending Approvals: {metrics['pending_approvals']}")
    print(f"Agent Executions: {metrics['agent_executions']} | Unresolved Errors: {metrics['errors_unresolved']}")
    return 0


def cmd_report() -> int:
    settings = get_settings()
    init_db(settings)
    with session_scope() as session:
        daily = ActivityLogger().generate_daily_report(session)
        print(daily.report_markdown)
    return 0


def cmd_dashboard(port: int | None = None) -> int:
    init_db(get_settings())
    dashboard_script = PROJECT_ROOT / "app" / "dashboard" / "main.py"
    if not dashboard_script.exists():
        print(f"Dashboard entry point not found: {dashboard_script}", file=sys.stderr)
        return 1
    cmd = [sys.executable, "-m", "streamlit", "run", str(dashboard_script)]
    if port:
        cmd.extend(["--server.port", str(port)])
    return subprocess.call(cmd, cwd=str(Path(PROJECT_ROOT)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="career-pilot",
        description="CAREER PILOT — Autonomous AI-Powered Personal Career Management System",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("init-db", help="Initialize database schema and seed default profile")
    sub.add_parser("status", help="Show live database & safety status summary")
    sub.add_parser("report", help="Generate and persist today's daily activity report")
    dash = sub.add_parser("dashboard", help="Launch the Streamlit dashboard")
    dash.add_argument("--port", type=int, default=None, help="Optional port for Streamlit")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "init-db":
        return cmd_init_db()
    if args.command == "status":
        return cmd_status()
    if args.command == "report":
        return cmd_report()
    return cmd_dashboard(port=getattr(args, "port", None))


if __name__ == "__main__":
    raise SystemExit(main())
