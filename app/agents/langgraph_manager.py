"""LangGraph Career Manager StateGraph orchestrator (Milestone 9).

Coordinates existing M2-M8 services without duplicating agents or storing secrets in graph state.
Supports durable SQLite checkpointing, conditional routing, pause/resume/cancel, and bounded retries.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.base import utc_now
from app.database.models import Opportunity, WorkflowExecution
from app.database.repositories.activity_repo import record_approval_request
from app.database.repositories.company_repo import list_companies
from app.database.repositories.workflow_repo import (
    create_or_get_workflow_execution,
    get_workflow_execution,
    record_node_execution,
)
from app.logging_system.activity_logger import ActivityLogger
from app.services.application_assistant.deadline_monitor import monitor_application_deadlines
from app.services.application_assistant.pipeline import ApplicationAssistantEngine
from app.services.company_intelligence.pipeline import CompanyIntelligenceEngine
from app.services.company_scoring.pipeline import CompanyScoringPipeline
from app.services.discovery.pipeline import InternshipDiscoveryEngine
from app.services.interview_prep.pipeline import InterviewPrepEngine
from app.services.market_intelligence.analyzer import MarketIntelligenceEngine
from app.services.recruiter_research.pipeline import RecruiterResearchEngine
from app.services.relationship_mapping.pipeline import RelationshipMappingEngine
from app.services.skill_gap.analyzer import SkillGapEngine

WorkflowType = Literal[
    "daily",
    "opportunity_eval",
    "company_recruiter",
    "application_prep",
    "resume_skill",
    "interview_prep",
    "weekly",
    "monthly",
]

WORKFLOW_TYPES: tuple[str, ...] = (
    "daily",
    "opportunity_eval",
    "company_recruiter",
    "application_prep",
    "resume_skill",
    "interview_prep",
    "weekly",
    "monthly",
)


class CareerManagerState(TypedDict, total=False):
    """Typed, secret-free LangGraph state persisted across nodes."""

    workflow_id: str
    workflow_type: str
    mode: str
    execution_status: str
    selected_opportunity_ids: list[str]
    selected_company_ids: list[str]
    discovered_count: int
    eligible_opportunity_ids: list[str]
    ineligible_opportunity_ids: list[str]
    company_research_count: int
    recruiter_research_count: int
    applications_prepared: list[str]
    skill_gap_summary: str
    interview_session_ids: list[str]
    market_report_id: str
    activity_report_id: str
    completed_nodes: list[str]
    failed_nodes: list[str]
    retry_count: int
    approval_required: bool
    approval_reason: str
    errors: list[str]
    timestamps: dict[str, str]


class CareerManagerGraph:
    """Compiles and executes the LangGraph Career Manager StateGraph."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.logger = activity_logger or ActivityLogger()
        self.graph = self._build_graph()

    def _run_node(
        self,
        state: CareerManagerState,
        node_name: str,
        fn: Any,
    ) -> dict[str, Any]:
        """Execute a node idempotently (skipping if already completed on resume), with bounded retry & logging."""
        completed = list(state.get("completed_nodes") or [])
        if node_name in completed:
            return {}

        wf_id = state["workflow_id"]
        if is_system_paused(self.session):
            record_node_execution(
                self.session,
                workflow_execution_id=wf_id,
                node_name=node_name,
                status="paused",
                output_summary="Skipped because system_paused=true.",
            )
            return {"execution_status": "paused"}

        wf_row = get_workflow_execution(self.session, wf_id)
        if wf_row and wf_row.status == "cancelled":
            return {"execution_status": "cancelled"}

        max_retries = self.settings.workflow_max_retries
        last_err = ""
        t0 = time.monotonic()

        for attempt in range(max_retries + 1):
            try:
                updates = fn(state) or {}
                elapsed = int((time.monotonic() - t0) * 1000)
                completed.append(node_name)
                timestamps = dict(state.get("timestamps") or {})
                timestamps[node_name] = utc_now().isoformat()

                record_node_execution(
                    self.session,
                    workflow_execution_id=wf_id,
                    node_name=node_name,
                    status="completed",
                    retry_count=attempt,
                    duration_ms=elapsed,
                    output_summary=str({k: v for k, v in updates.items() if k != "timestamps"})[:300],
                )
                self.logger.log_action(
                    self.session,
                    agent_name="career_manager",
                    task_description=f"Workflow {wf_id} node '{node_name}' completed",
                    execution_status="success",
                    input_reference=wf_id,
                    duration_ms=elapsed,
                )
                updates["completed_nodes"] = completed
                updates["timestamps"] = timestamps
                self._persist_checkpoint(wf_id, node_name, updates)
                return updates
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < max_retries:
                    continue

        elapsed = int((time.monotonic() - t0) * 1000)
        failed = list(state.get("failed_nodes") or [])
        failed.append(node_name)
        errors = list(state.get("errors") or [])
        errors.append(f"{node_name}: {last_err}")

        record_node_execution(
            self.session,
            workflow_execution_id=wf_id,
            node_name=node_name,
            status="failed",
            retry_count=max_retries,
            duration_ms=elapsed,
            error_details=last_err,
        )
        self.logger.log_action(
            self.session,
            agent_name="career_manager",
            task_description=f"Workflow {wf_id} node '{node_name}' failed",
            execution_status="failed",
            input_reference=wf_id,
            error_details=last_err,
            duration_ms=elapsed,
        )
        return {
            "failed_nodes": failed,
            "errors": errors,
            "retry_count": int(state.get("retry_count") or 0) + max_retries,
        }

    def _persist_checkpoint(self, wf_id: str, node_name: str, updates: dict[str, Any]) -> None:
        wf_row = get_workflow_execution(self.session, wf_id)
        if wf_row is None:
            return
        wf_row.current_node = node_name
        if "completed_nodes" in updates:
            wf_row.completed_nodes = list(updates["completed_nodes"])
        if "failed_nodes" in updates:
            wf_row.failed_nodes = list(updates["failed_nodes"])
        snap = dict(wf_row.state_snapshot or {})
        snap.update(updates)
        wf_row.state_snapshot = snap
        self.session.flush()

    # ------------------------------------------------------------------ Graph Nodes
    def _node_discovery(self, state: CareerManagerState) -> dict[str, Any]:
        def _exec(s: CareerManagerState) -> dict[str, Any]:
            if s.get("workflow_type") not in ("daily", "opportunity_eval"):
                return {}
            mode: Literal["live", "mock"] = "mock" if s.get("mode") == "mock" else "live"
            res = InternshipDiscoveryEngine(settings=self.settings, activity_logger=self.logger).run(
                self.session, mode=mode, max_results_per_query=3
            )
            opps = list(self.session.scalars(select(Opportunity)).all())
            return {
                "discovered_count": res.opportunities_saved,
                "selected_opportunity_ids": [o.id for o in opps],
            }
        return self._run_node(state, "opportunity_discovery", _exec)

    def _node_evaluation(self, state: CareerManagerState) -> dict[str, Any]:
        def _exec(s: CareerManagerState) -> dict[str, Any]:
            opps = list(self.session.scalars(select(Opportunity)).all())
            eligible: list[str] = []
            ineligible: list[str] = []
            for o in opps:
                if o.eligibility_status == "ineligible":
                    ineligible.append(o.id)
                else:
                    eligible.append(o.id)
            return {
                "eligible_opportunity_ids": eligible,
                "ineligible_opportunity_ids": ineligible,
            }
        return self._run_node(state, "opportunity_evaluation", _exec)

    def _node_company_and_recruiter(self, state: CareerManagerState) -> dict[str, Any]:
        def _exec(s: CareerManagerState) -> dict[str, Any]:
            if s.get("workflow_type") not in ("daily", "company_recruiter"):
                return {}
            mode: Literal["live", "mock"] = "mock" if s.get("mode") == "mock" else "live"
            companies = list_companies(self.session, limit=10)
            c_ids = [c.id for c in companies]
            comp_res = CompanyIntelligenceEngine(settings=self.settings, activity_logger=self.logger).research_companies(
                self.session, mode=mode
            )
            CompanyScoringPipeline(settings=self.settings, activity_logger=self.logger).score_companies(
                self.session
            )
            rec_res = RecruiterResearchEngine(settings=self.settings, activity_logger=self.logger).research_for_companies(
                self.session, company_ids=c_ids or None, mode=mode
            )
            RelationshipMappingEngine(activity_logger=self.logger).run_mapping(self.session)
            return {
                "company_research_count": comp_res.companies_created + comp_res.companies_updated,
                "recruiter_research_count": rec_res.recruiters_created + rec_res.recruiters_updated,
                "selected_company_ids": c_ids,
            }
        return self._run_node(state, "company_and_recruiter_research", _exec)

    def _node_application_prep(self, state: CareerManagerState) -> dict[str, Any]:
        def _exec(s: CareerManagerState) -> dict[str, Any]:
            if s.get("workflow_type") not in ("daily", "application_prep", "weekly"):
                return {}
            monitor_application_deadlines(self.session, settings=self.settings)
            eligible_ids = list(s.get("eligible_opportunity_ids") or [])
            if not eligible_ids:
                return {"applications_prepared": []}
            engine = ApplicationAssistantEngine(settings=self.settings, activity_logger=self.logger)
            prepared: list[str] = []
            for oid in eligible_ids[:3]:
                res = engine.prepare_from_opportunity(
                    self.session, oid, is_mock=(s.get("mode") == "mock")
                )
                prepared.append(res.application_id)
            return {
                "applications_prepared": prepared,
                "approval_required": bool(prepared),
                "approval_reason": "Prepared applications require explicit user approval before submission." if prepared else "",
            }
        return self._run_node(state, "application_preparation", _exec)

    def _node_skill_gap(self, state: CareerManagerState) -> dict[str, Any]:
        def _exec(s: CareerManagerState) -> dict[str, Any]:
            if s.get("workflow_type") not in ("daily", "resume_skill", "weekly"):
                return {}
            rep = SkillGapEngine(activity_logger=self.logger).run_analysis(self.session, persist=True)
            return {
                "skill_gap_summary": f"demonstrated={rep.demonstrated_count}, missing={rep.missing_count}"
            }
        return self._run_node(state, "skill_gap_analysis", _exec)

    def _node_interview_prep(self, state: CareerManagerState) -> dict[str, Any]:
        def _exec(s: CareerManagerState) -> dict[str, Any]:
            if s.get("workflow_type") not in ("daily", "interview_prep", "weekly"):
                return {}
            engine = InterviewPrepEngine(settings=self.settings, activity_logger=self.logger)
            engine.build_personalized_roadmap(self.session, max_daily_tasks=3)
            elig = list(s.get("eligible_opportunity_ids") or [])
            if s.get("workflow_type") == "interview_prep":
                ivs, _ = engine.start_mock_session(
                    self.session, opportunity_id=elig[0] if elig else None
                )
                return {"interview_session_ids": [ivs.id]}
            return {}
        return self._run_node(state, "interview_preparation", _exec)

    def _node_market_and_reports(self, state: CareerManagerState) -> dict[str, Any]:
        def _exec(s: CareerManagerState) -> dict[str, Any]:
            wf_type = s.get("workflow_type", "daily")
            mkt_engine = MarketIntelligenceEngine(activity_logger=self.logger)
            updates: dict[str, Any] = {}
            if wf_type in ("weekly", "monthly"):
                rep = mkt_engine.generate_market_report(
                    self.session,
                    report_type="monthly" if wf_type == "monthly" else "weekly",
                )
                updates["market_report_id"] = rep.id
            else:
                mkt_engine.sync_observations_from_opportunities(self.session)

            if wf_type == "weekly":
                act_rep = self.logger.generate_weekly_report(self.session)
                updates["activity_report_id"] = act_rep.id
            elif wf_type == "monthly":
                act_rep = self.logger.generate_monthly_report(self.session)
                updates["activity_report_id"] = act_rep.id
            else:
                act_rep = self.logger.generate_daily_report(self.session)
                updates["activity_report_id"] = act_rep.id
            return updates
        return self._run_node(state, "market_and_reports", _exec)

    def _route_after_eval(self, state: CareerManagerState) -> str:
        if state.get("execution_status") in ("paused", "cancelled"):
            return END
        return "company_and_recruiter_research"

    def _route_after_prep(self, state: CareerManagerState) -> str:
        if state.get("execution_status") in ("paused", "cancelled"):
            return END
        return "skill_gap_analysis"

    def _build_graph(self):
        builder = StateGraph(CareerManagerState)
        builder.add_node("opportunity_discovery", self._node_discovery)
        builder.add_node("opportunity_evaluation", self._node_evaluation)
        builder.add_node("company_and_recruiter_research", self._node_company_and_recruiter)
        builder.add_node("application_preparation", self._node_application_prep)
        builder.add_node("skill_gap_analysis", self._node_skill_gap)
        builder.add_node("interview_preparation", self._node_interview_prep)
        builder.add_node("market_and_reports", self._node_market_and_reports)

        builder.add_edge(START, "opportunity_discovery")
        builder.add_edge("opportunity_discovery", "opportunity_evaluation")
        builder.add_conditional_edges(
            "opportunity_evaluation",
            self._route_after_eval,
            {"company_and_recruiter_research": "company_and_recruiter_research", END: END},
        )
        builder.add_edge("company_and_recruiter_research", "application_preparation")
        builder.add_conditional_edges(
            "application_preparation",
            self._route_after_prep,
            {"skill_gap_analysis": "skill_gap_analysis", END: END},
        )
        builder.add_edge("skill_gap_analysis", "interview_preparation")
        builder.add_edge("interview_preparation", "market_and_reports")
        builder.add_edge("market_and_reports", END)
        return builder.compile()

    def run_workflow(
        self,
        *,
        workflow_type: WorkflowType = "daily",
        mode: Literal["live", "mock"] = "mock",
        idempotency_key: str | None = None,
    ) -> WorkflowExecution:
        """Execute or resume a durable LangGraph workflow."""
        key = idempotency_key or f"{workflow_type}:{mode}:{uuid.uuid4().hex[:12]}"
        wf_row, created = create_or_get_workflow_execution(
            self.session,
            idempotency_key=key,
            workflow_type=workflow_type,
            mode=mode,
            max_retries=self.settings.workflow_max_retries,
        )
        if not created and wf_row.status == "completed":
            return wf_row

        if is_system_paused(self.session):
            wf_row.status = "paused"
            self.logger.log_action(
                self.session,
                agent_name="career_manager",
                task_description=f"Workflow {workflow_type} paused (system_paused=true)",
                execution_status="skipped",
                input_reference=wf_row.id,
            )
            self.session.flush()
            return wf_row

        initial_state: CareerManagerState = dict(wf_row.state_snapshot or {})  # type: ignore[assignment]
        initial_state.update(
            {
                "workflow_id": wf_row.id,
                "workflow_type": workflow_type,
                "mode": mode,
                "completed_nodes": list(wf_row.completed_nodes or []),
                "failed_nodes": list(wf_row.failed_nodes or []),
                "execution_status": "running",
            }
        )

        final_state: CareerManagerState = self.graph.invoke(initial_state)

        wf_row.state_snapshot = dict(final_state)
        wf_row.completed_nodes = list(final_state.get("completed_nodes") or [])
        wf_row.failed_nodes = list(final_state.get("failed_nodes") or [])
        wf_row.retry_count = int(final_state.get("retry_count") or 0)
        wf_row.approval_required = bool(final_state.get("approval_required", False))
        errs = list(final_state.get("errors") or [])
        wf_row.error_summary = "; ".join(errs)

        if final_state.get("execution_status") in ("paused", "cancelled"):
            wf_row.status = str(final_state["execution_status"])
        elif wf_row.failed_nodes:
            wf_row.status = "failed"
        elif wf_row.approval_required:
            wf_row.status = "awaiting_approval"
            record_approval_request(
                self.session,
                action_type="workflow_external_action",
                agent_name="career_manager",
                title=f"Approve prepared actions from {workflow_type} workflow",
                summary=str(final_state.get("approval_reason") or "External actions require explicit user approval."),
                payload_preview={"applications_prepared": final_state.get("applications_prepared", [])},
                target_table="workflow_executions",
                target_id=wf_row.id,
            )
        else:
            wf_row.status = "completed"
            wf_row.completed_at = utc_now()

        self.session.flush()
        return wf_row


def cancel_workflow(session: Session, workflow_id: str) -> WorkflowExecution:
    wf = get_workflow_execution(session, workflow_id)
    if wf is None:
        raise ValueError(f"WorkflowExecution '{workflow_id}' not found.")
    wf.status = "cancelled"
    wf.cancelled_at = utc_now()
    session.flush()
    return wf


def pause_workflow(session: Session, workflow_id: str) -> WorkflowExecution:
    wf = get_workflow_execution(session, workflow_id)
    if wf is None:
        raise ValueError(f"WorkflowExecution '{workflow_id}' not found.")
    wf.status = "paused"
    session.flush()
    return wf
