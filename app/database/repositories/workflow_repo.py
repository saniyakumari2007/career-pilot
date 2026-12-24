"""Repository for persistent WorkflowExecution, WorkflowNodeExecution, and Scheduler tables."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    SchedulerExecutionHistory,
    SchedulerJobConfig,
    WorkflowExecution,
    WorkflowNodeExecution,
)


def create_or_get_workflow_execution(
    session: Session,
    *,
    idempotency_key: str,
    workflow_type: str,
    mode: str = "mock",
    max_retries: int = 2,
    initial_state: dict[str, Any] | None = None,
) -> tuple[WorkflowExecution, bool]:
    """Create a durable WorkflowExecution or return existing if idempotency_key matches."""
    existing = session.scalar(
        select(WorkflowExecution).where(WorkflowExecution.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing, False

    row = WorkflowExecution(
        idempotency_key=idempotency_key,
        workflow_type=workflow_type,
        mode=mode,
        status="running",
        max_retries=max_retries,
        state_snapshot=dict(initial_state or {}),
        started_at=utc_now(),
    )
    session.add(row)
    session.flush()
    return row, True


def get_workflow_execution(session: Session, workflow_id: str) -> WorkflowExecution | None:
    return session.get(WorkflowExecution, workflow_id)


def list_workflow_executions(session: Session, *, limit: int = 100) -> list[WorkflowExecution]:
    stmt = select(WorkflowExecution).order_by(desc(WorkflowExecution.created_at)).limit(limit)
    return list(session.scalars(stmt).all())


def record_node_execution(
    session: Session,
    *,
    workflow_execution_id: str,
    node_name: str,
    status: str,
    retry_count: int = 0,
    duration_ms: int | None = None,
    output_summary: str = "",
    error_details: str = "",
) -> WorkflowNodeExecution:
    row = WorkflowNodeExecution(
        workflow_execution_id=workflow_execution_id,
        node_name=node_name,
        status=status,
        retry_count=retry_count,
        duration_ms=duration_ms,
        output_summary=output_summary,
        error_details=error_details,
    )
    session.add(row)
    session.flush()
    return row


def list_node_executions(session: Session, workflow_execution_id: str) -> list[WorkflowNodeExecution]:
    stmt = (
        select(WorkflowNodeExecution)
        .where(WorkflowNodeExecution.workflow_execution_id == workflow_execution_id)
        .order_by(WorkflowNodeExecution.executed_at.asc())
    )
    return list(session.scalars(stmt).all())


def upsert_scheduler_job(
    session: Session,
    *,
    job_id: str,
    job_name: str,
    workflow_type: str,
    schedule_spec: str,
    enabled: bool = True,
    next_run_at: datetime | None = None,
) -> SchedulerJobConfig:
    row = session.get(SchedulerJobConfig, job_id)
    if row is None:
        row = SchedulerJobConfig(
            job_id=job_id,
            job_name=job_name,
            workflow_type=workflow_type,
            schedule_spec=schedule_spec,
            enabled=enabled,
            next_run_at=next_run_at,
        )
        session.add(row)
        session.flush()
        return row
    row.job_name = job_name
    row.workflow_type = workflow_type
    row.schedule_spec = schedule_spec
    if next_run_at is not None:
        row.next_run_at = next_run_at
    session.flush()
    return row


def list_scheduler_jobs(session: Session) -> list[SchedulerJobConfig]:
    return list(session.scalars(select(SchedulerJobConfig).order_by(SchedulerJobConfig.job_id.asc())).all())


def toggle_scheduler_job(session: Session, job_id: str, enabled: bool) -> SchedulerJobConfig:
    row = session.get(SchedulerJobConfig, job_id)
    if row is None:
        raise ValueError(f"SchedulerJobConfig '{job_id}' not found.")
    row.enabled = enabled
    session.flush()
    return row


def record_scheduler_run(
    session: Session,
    *,
    job_id: str,
    status: str,
    workflow_execution_id: str | None = None,
    duration_ms: int | None = None,
    error_details: str = "",
) -> SchedulerExecutionHistory:
    job = session.get(SchedulerJobConfig, job_id)
    if job is not None:
        job.last_run_at = utc_now()
        job.last_status = status

    entry = SchedulerExecutionHistory(
        job_id=job_id,
        workflow_execution_id=workflow_execution_id,
        status=status,
        duration_ms=duration_ms,
        error_details=error_details,
    )
    session.add(entry)
    session.flush()
    return entry


def list_scheduler_history(session: Session, *, limit: int = 100) -> list[SchedulerExecutionHistory]:
    stmt = select(SchedulerExecutionHistory).order_by(desc(SchedulerExecutionHistory.executed_at)).limit(limit)
    return list(session.scalars(stmt).all())
