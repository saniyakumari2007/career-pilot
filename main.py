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


def cmd_discover(*, mock: bool = False, query: str | None = None, max_results: int = 5) -> int:
    from app.services.discovery.pipeline import InternshipDiscoveryEngine

    settings = get_settings()
    init_db(settings)
    engine = InternshipDiscoveryEngine(settings=settings)
    queries = [query] if query else None
    mode = "mock" if mock else "live"
    with session_scope() as session:
        result = engine.run(
            session,
            queries=queries,
            mode=mode,
            max_results_per_query=max_results,
        )
    print(f"CAREER PILOT — DISCOVERY RUN ({result.mode.upper()} MODE)")
    print(f"Paused: {result.paused}")
    print(f"Queries executed: {len(result.queries_executed)}")
    print(f"Search results received: {result.search_results_received}")
    print(f"Official career pages identified: {result.career_pages_identified}")
    print(f"Opportunities extracted: {result.opportunities_extracted}")
    print(f"Opportunities saved: {result.opportunities_saved}")
    print(f"Duplicates skipped: {result.duplicates_skipped}")
    print(f"Expired flagged: {result.expired_flagged}")
    if result.errors:
        print("Errors:")
        for err in result.errors:
            print(f"  - {err}")
        return 1 if result.opportunities_saved == 0 else 0
    return 0


def cmd_workflow_run(workflow_type: str, *, mock: bool = True) -> int:
    from app.agents.langgraph_manager import CareerManagerGraph

    settings = get_settings()
    init_db(settings)
    mode = "mock" if mock else "live"
    with session_scope() as session:
        wf = CareerManagerGraph(session, settings=settings).run_workflow(
            workflow_type=workflow_type,  # type: ignore[arg-type]
            mode=mode,  # type: ignore[arg-type]
        )
        print(f"Workflow {wf.id} ({wf.workflow_type}, {wf.mode}) -> status={wf.status}")
        print(f"Completed nodes: {', '.join(wf.completed_nodes or []) or 'none'}")
        if wf.failed_nodes:
            print(f"Failed nodes: {', '.join(wf.failed_nodes)}")
            return 1
    return 0


def cmd_workflow_history(limit: int = 20) -> int:
    from app.database.repositories.workflow_repo import list_workflow_executions

    settings = get_settings()
    init_db(settings)
    with session_scope() as session:
        rows = list_workflow_executions(session, limit=limit)
    if not rows:
        print("No workflow executions recorded.")
        return 0
    for r in rows:
        print(f"{r.id} | {r.workflow_type} | {r.mode} | {r.status} | nodes={len(r.completed_nodes or [])}")
    return 0


def cmd_workflow_retry(workflow_id: str) -> int:
    from app.agents.langgraph_manager import CareerManagerGraph
    from app.database.repositories.workflow_repo import get_workflow_execution

    settings = get_settings()
    init_db(settings)
    with session_scope() as session:
        existing = get_workflow_execution(session, workflow_id)
        if existing is None:
            print(f"Workflow '{workflow_id}' not found.", file=sys.stderr)
            return 1
        wf = CareerManagerGraph(session, settings=settings).run_workflow(
            workflow_type=existing.workflow_type,  # type: ignore[arg-type]
            mode=existing.mode,  # type: ignore[arg-type]
            idempotency_key=existing.idempotency_key,
        )
        print(f"Retried workflow {wf.id} -> status={wf.status}")
    return 0


def cmd_scheduler_status() -> int:
    from app.database.repositories.workflow_repo import list_scheduler_jobs
    from app.services.scheduler_service import get_scheduler_singleton

    settings = get_settings()
    init_db(settings)
    sched = get_scheduler_singleton(settings)
    with session_scope() as session:
        sched.sync_job_definitions(session)
        jobs = list_scheduler_jobs(session)
    st_info = sched.status()
    print(f"Scheduler running={st_info['running']} paused={st_info['paused']} tz={st_info['timezone']} jobs={len(jobs)}")
    for j in jobs:
        print(f"  - {j.job_id}: enabled={j.enabled} schedule='{j.schedule_spec}' last_status={j.last_status}")
    return 0


def cmd_scheduler_start(*, run_once_seconds: int = 0) -> int:
    import time
    from app.services.scheduler_service import get_scheduler_singleton

    settings = get_settings()
    init_db(settings)
    sched = get_scheduler_singleton(settings)
    started = sched.start()
    print(f"Scheduler started={started} (running={sched.is_running}, tz={settings.app_timezone})")
    if run_once_seconds > 0:
        time.sleep(run_once_seconds)
        sched.stop()
        print("Scheduler stopped cleanly.")
    return 0


def cmd_scheduler_stop() -> int:
    from app.services.scheduler_service import get_scheduler_singleton

    sched = get_scheduler_singleton(get_settings())
    sched.stop()
    print("Scheduler stopped.")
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
    disc = sub.add_parser("discover", help="Run the Milestone 2 internship discovery engine")
    disc.add_argument(
        "--mock",
        action="store_true",
        help="Run with clearly labeled offline mock fixtures (no paid APIs)",
    )
    disc.add_argument("--query", type=str, default=None, help="Optional single custom search query")
    disc.add_argument("--max-results", type=int, default=5, help="Max results per query (1-10)")
    dash = sub.add_parser("dashboard", help="Launch the Streamlit dashboard")
    dash.add_argument("--port", type=int, default=None, help="Optional port for Streamlit")

    wf_run = sub.add_parser("workflow-run", help="Run a LangGraph Career Manager workflow")
    wf_run.add_argument("workflow_type", choices=["daily", "opportunity_eval", "company_recruiter", "application_prep", "resume_skill", "interview_prep", "weekly", "monthly"])
    wf_run.add_argument("--live", action="store_true", help="Run in live mode instead of mock mode")

    sub.add_parser("workflow-history", help="Show recent LangGraph workflow executions")
    wf_retry = sub.add_parser("workflow-retry", help="Retry or resume a workflow by ID")
    wf_retry.add_argument("workflow_id", type=str)

    sub.add_parser("scheduler-status", help="Show APScheduler status and registered jobs")
    sch_start = sub.add_parser("scheduler-start", help="Start the APScheduler background service")
    sch_start.add_argument("--seconds", type=int, default=0, help="Optional run duration before clean shutdown")
    sub.add_parser("scheduler-stop", help="Stop the APScheduler background service")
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
    if args.command == "discover":
        return cmd_discover(
            mock=args.mock,
            query=args.query,
            max_results=args.max_results,
        )
    if args.command == "workflow-run":
        return cmd_workflow_run(args.workflow_type, mock=not args.live)
    if args.command == "workflow-history":
        return cmd_workflow_history()
    if args.command == "workflow-retry":
        return cmd_workflow_retry(args.workflow_id)
    if args.command == "scheduler-status":
        return cmd_scheduler_status()
    if args.command == "scheduler-start":
        return cmd_scheduler_start(run_once_seconds=args.seconds)
    if args.command == "scheduler-stop":
        return cmd_scheduler_stop()
    return cmd_dashboard(port=getattr(args, "port", None))


if __name__ == "__main__":
    raise SystemExit(main())
