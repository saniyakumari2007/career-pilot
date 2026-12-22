"""Company Priority Scoring & Verification Pipeline (Milestone 3 Phase 4)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.models import Company, Opportunity
from app.database.repositories.company_repo import (
    get_company_by_id,
    list_companies,
    update_company_score,
)
from app.database.repositories.profile_repo import get_profile
from app.logging_system.activity_logger import ActivityLogger
from app.services.company_scoring.schemas import CompanyScoreResult, ScoringRunResult
from app.services.company_scoring.scoring_engine import (
    compute_dependency_fingerprint,
    evaluate_company_priority,
)


def _company_to_dict(c: Company) -> dict[str, Any]:
    return {
        "id": c.id,
        "name": c.name,
        "domain": c.domain,
        "website_url": c.website_url,
        "careers_url": c.careers_url,
        "organization_category": c.organization_category,
        "verification_status": c.verification_status,
        "locations": list(c.locations or []),
        "headquarters_location": c.headquarters_location,
        "primary_products": c.primary_products,
        "ai_ml_activities": c.ai_ml_activities,
        "research_activities": c.research_activities,
        "technical_domains": list(c.technical_domains or []),
        "relevant_departments": list(c.relevant_departments or []),
        "internship_availability": c.internship_availability,
        "internship_information": c.internship_information,
        "recruitment_info": c.recruitment_info,
        "hiring_signals": list(c.hiring_signals or []),
        "source_urls": list(c.source_urls or []),
        "last_researched_at": c.last_researched_at,
    }


def _profile_to_dict(p: Any) -> dict[str, Any]:
    return {
        "academic_year": p.academic_year,
        "degree": p.degree,
        "cgpa": p.cgpa,
        "primary_interests": list(p.primary_interests or []),
        "target_window": p.target_window,
        "preferred_duration": p.preferred_duration,
        "location_priorities": list(p.location_priorities or []),
        "paid_preferred": bool(p.paid_preferred),
    }


def _opp_to_dict(o: Opportunity) -> dict[str, Any]:
    return {
        "id": o.id,
        "relevance_score": o.relevance_score,
        "deadline": o.deadline,
        "application_status": o.application_status,
        "updated_at": o.updated_at,
        "discovered_at": o.discovered_at,
    }


class CompanyScoringPipeline:
    """Coordinates deterministic company priority scoring and atomic persistence."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._logger = activity_logger or ActivityLogger()

    def score_companies(
        self,
        session: Session,
        company_ids: list[str] | None = None,
        *,
        force_recalculate: bool = False,
        ignore_pause: bool = False,
        now_utc: datetime | None = None,
    ) -> ScoringRunResult:
        """Score specified companies (or all persisted companies) deterministically."""
        result = ScoringRunResult()
        if not ignore_pause and is_system_paused(session):
            result.paused = True
            exec_row = self._logger.log_action(
                session,
                agent_name="company_scoring",
                task_description="Skipped company scoring: system is paused",
                execution_status="skipped",
                output_summary="No scores updated while system_paused=true.",
            )
            result.execution_id = exec_row.id
            return result

        profile = _profile_to_dict(get_profile(session))
        ref_now = now_utc or datetime.now(timezone.utc)

        if company_ids is not None:
            targets = [c for cid in company_ids if (c := get_company_by_id(session, cid)) is not None]
        else:
            targets = list_companies(session, limit=500)

        for comp in targets:
            result.companies_evaluated += 1
            comp_dict = _company_to_dict(comp)
            linked_opps = [
                _opp_to_dict(o)
                for o in session.scalars(
                    select(Opportunity).where(Opportunity.company_id == comp.id)
                ).all()
            ]
            current_fp = compute_dependency_fingerprint(
                company=comp_dict,
                profile=profile,
                opportunities=linked_opps,
            )
            existing_fp = (comp.company_score_breakdown or {}).get("dependency_fingerprint")
            if not force_recalculate and existing_fp == current_fp and comp.company_score_updated_at is not None:
                result.companies_skipped_unchanged += 1
                result.company_ids.append(comp.id)
                continue

            try:
                score_res: CompanyScoreResult = evaluate_company_priority(
                    company=comp_dict,
                    profile=profile,
                    opportunities=linked_opps,
                    now_utc=ref_now,
                    stale_days=self._settings.discovery_stale_days,
                )
                update_company_score(
                    session,
                    comp.id,
                    priority_score=score_res.company_priority_score,
                    score_breakdown=score_res.to_breakdown_dict(),
                    score_explanation=score_res.explanation,
                    updated_at=ref_now,
                )
                result.companies_updated += 1
                result.company_ids.append(comp.id)
            except Exception as exc:
                result.companies_failed += 1
                result.errors.append(f"Scoring failed for '{comp.name}': {exc}")
                self._logger.log_error(
                    session,
                    component="company_scoring.pipeline",
                    message=f"Scoring failed for company {comp.id}: {exc}",
                    exc=exc,
                )

        status = "success"
        if result.errors and result.companies_updated == 0:
            status = "failed"
        elif result.errors:
            status = "partial"

        exec_row = self._logger.log_action(
            session,
            agent_name="company_scoring",
            task_description="Executed deterministic company priority scoring",
            execution_status=status,
            output_summary=(
                f"evaluated={result.companies_evaluated} updated={result.companies_updated} "
                f"skipped={result.companies_skipped_unchanged} failed={result.companies_failed}"
            ),
            error_details=" | ".join(result.errors)[:1000],
        )
        result.execution_id = exec_row.id
        return result
