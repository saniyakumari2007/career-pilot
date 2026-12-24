"""Milestone 5 LinkedIn Networking & Relationship Assistant pipeline.

Compliance guarantees:
- Zero LinkedIn scraping, login automation, cookie storage, or automated sending.
- Reuses permitted public search (`RecruiterResearchEngine` / `RelationshipMappingEngine`) in live mode.
- Strict separation between `mode="live"` and `mode="mock"`.
- Respects `is_system_paused(session)` and logs every run via `ActivityLogger`.
"""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.models import Company, NetworkingHistory, Opportunity, Recruiter
from app.database.repositories.company_repo import get_company_by_id, list_companies
from app.database.repositories.networking_repo import create_networking_record
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.recruiter_repo import (
    build_recruiter_dedup_key,
    create_recruiter,
    get_recruiter_by_dedup_key,
)
from app.logging_system.activity_logger import ActivityLogger
from app.services.linkedin_networking.message_generator import LinkedInMessageGenerator
from app.services.linkedin_networking.mock_provider import get_mock_linkedin_search_results
from app.services.linkedin_networking.relevance import score_networking_relevance
from app.services.linkedin_networking.schemas import (
    GeneratedLinkedInMessage,
    LinkedInDiscoveryResult,
    LinkedInMessageRequest,
)
from app.services.recruiter_research.pipeline import RecruiterResearchEngine
from app.services.relationship_mapping.pipeline import RelationshipMappingEngine


def run_linkedin_discovery_pipeline(
    session: Session,
    *,
    company_id: str | None = None,
    company_name: str | None = None,
    mode: Literal["live", "mock"] = "live",
    max_results: int = 5,
    settings: Settings | None = None,
) -> LinkedInDiscoveryResult:
    """Discover publicly available professional contacts via permitted search without scraping LinkedIn."""
    cfg = settings or get_settings()
    activity_logger = ActivityLogger()
    run_id = f"lin_{uuid.uuid4().hex[:12]}"

    if is_system_paused(session):
        activity_logger.log_action(
            session,
            agent_name="linkedin_networking",
            task_description=f"Skipped LinkedIn contact discovery ({mode} mode): system is paused",
            execution_status="skipped",
            output_summary="No external calls executed while system_paused=true.",
        )
        return LinkedInDiscoveryResult(
            mode=mode,
            company_id=company_id,
            company_name=company_name or "",
            status="paused",
            activity_run_id=run_id,
        )

    company: Company | None = None
    if company_id:
        company = get_company_by_id(session, company_id)
    elif company_name:
        matches = list_companies(session, search_query=company_name, limit=5)
        for item in matches:
            if item.name.strip().lower() == company_name.strip().lower():
                company = item
                break

    if company is None:
        msg = "Target company not found in database. Research the company first."
        activity_logger.log_action(
            session,
            agent_name="linkedin_networking",
            task_description="LinkedIn contact discovery failed: company not found",
            execution_status="failed",
            input_reference=company_id or company_name or "",
            error_details=msg,
        )
        return LinkedInDiscoveryResult(
            mode=mode,
            company_id=company_id,
            company_name=company_name or "",
            status="failed",
            errors=[msg],
            activity_run_id=run_id,
        )

    if mode == "mock":
        snippets = get_mock_linkedin_search_results(company.name)
        saved = 0
        for item in snippets[:max_results]:
            title = item["title"]
            name = title.split(" - ")[0].strip()
            role = title.split(" - ")[1].split("|")[0].strip() if " - " in title else "Professional"
            source_url = item["url"]
            profile_url = source_url if "linkedin.com/in/" in source_url else None
            dedup_key = build_recruiter_dedup_key(
                name=name,
                company_name=company.name,
                public_profile_url=profile_url,
                source_url=source_url,
            )
            existing = get_recruiter_by_dedup_key(session, dedup_key)
            if existing is None:
                create_recruiter(
                    session,
                    dedup_key=dedup_key,
                    company_id=company.id,
                    name=name,
                    role=role,
                    company_name=company.name,
                    public_profile_url=profile_url,
                    source_url=source_url,
                    verification_status="partially_verified",
                    relevance_score=80.0,
                    relevance_note=item["content"],
                    source_note="Mock permitted public search snippet (M5)",
                )
                saved += 1

        mapping_summary = RelationshipMappingEngine(activity_logger=activity_logger).run_mapping(
            session, company_ids=[company.id]
        )
        activity_logger.log_action(
            session,
            agent_name="linkedin_networking",
            task_description=f"Mock LinkedIn discovery completed for {company.name}",
            execution_status="success",
            input_reference=company.id,
            output_summary=(
                f"saved={saved}, links_created={mapping_summary.links_created}"
            ),
        )
        return LinkedInDiscoveryResult(
            mode="mock",
            company_id=company.id,
            company_name=company.name,
            contacts_discovered=len(snippets[:max_results]),
            contacts_saved=saved,
            links_created=mapping_summary.links_created,
            status="completed",
            activity_run_id=run_id,
        )

    # Live mode: strictly delegate to M3 Phase 5 & 6 permitted public search pipelines (never mock fallback)
    try:
        research_res = RecruiterResearchEngine(
            settings=cfg, activity_logger=activity_logger
        ).research_for_companies(
            session,
            company_ids=[company.id],
            mode="live",
            max_results_per_query=max_results,
        )
        mapping_res = RelationshipMappingEngine(activity_logger=activity_logger).run_mapping(
            session, company_ids=[company.id]
        )
        status_val: Literal["completed", "paused", "failed"] = (
            "failed" if research_res.errors and research_res.contacts_extracted == 0 else "completed"
        )
        activity_logger.log_action(
            session,
            agent_name="linkedin_networking",
            task_description=f"Live permitted public contact discovery for {company.name}",
            execution_status="success" if status_val == "completed" else "failed",
            input_reference=company.id,
            output_summary=(
                f"extracted={research_res.contacts_extracted}, saved={research_res.contacts_saved}, "
                f"links={mapping_res.links_created}"
            ),
            error_details="; ".join(research_res.errors),
        )
        return LinkedInDiscoveryResult(
            mode="live",
            company_id=company.id,
            company_name=company.name,
            contacts_discovered=research_res.contacts_extracted,
            contacts_saved=research_res.contacts_saved,
            contacts_updated=research_res.contacts_updated,
            links_created=mapping_res.links_created,
            status=status_val,
            errors=list(research_res.errors),
            activity_run_id=run_id,
        )
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        activity_logger.log_action(
            session,
            agent_name="linkedin_networking",
            task_description=f"Live LinkedIn contact discovery failed for {company.name}",
            execution_status="failed",
            input_reference=company.id,
            error_details=err,
        )
        return LinkedInDiscoveryResult(
            mode="live",
            company_id=company.id,
            company_name=company.name,
            status="failed",
            errors=[err],
            activity_run_id=run_id,
        )


def generate_and_save_networking_message(
    session: Session,
    request: LinkedInMessageRequest,
    *,
    settings: Settings | None = None,
    mock_mode: bool = False,
    respect_pause: bool = True,
) -> tuple[NetworkingHistory, GeneratedLinkedInMessage]:
    """Generate a grounded LinkedIn message draft and persist it for manual user review."""
    cfg = settings or get_settings()
    activity_logger = ActivityLogger()

    if respect_pause and is_system_paused(session):
        raise RuntimeError("System is currently paused. Resume the system before generating drafts.")

    recruiter = session.get(Recruiter, request.recruiter_id)
    if recruiter is None:
        raise ValueError(f"Recruiter '{request.recruiter_id}' not found.")

    company_id = request.company_id or recruiter.company_id
    company = session.get(Company, company_id) if company_id else None
    opportunity = session.get(Opportunity, request.opportunity_id) if request.opportunity_id else None
    profile = get_profile(session)

    relevance = score_networking_relevance(
        recruiter,
        company=company,
        opportunity=opportunity,
        profile=profile,
    )

    generator = LinkedInMessageGenerator(settings=cfg)
    generated = generator.generate(
        message_type=request.message_type,
        recruiter=recruiter,
        company=company,
        opportunity=opportunity,
        profile=profile,
        custom_focus=request.custom_focus,
        use_llm=request.use_llm,
        mock_mode=mock_mode,
    )

    evidence_sources = [
        url for url in (recruiter.source_url, recruiter.public_profile_url) if url
    ]
    note_summary = (
        f"Relevance {relevance.score:.1f}/100 ({relevance.confidence}); "
        f"mode={generated.generation_mode}; manual send required."
    )

    record = create_networking_record(
        session,
        recruiter_id=recruiter.id,
        company_id=company.id if company else None,
        opportunity_id=opportunity.id if opportunity else None,
        parent_networking_id=request.parent_networking_id,
        message_type=request.message_type,
        public_profile_url=recruiter.public_profile_url,
        draft_content=generated.content,
        status="Ready for Review",
        approval_status="pending",
        evidence_sources=evidence_sources,
        notes=note_summary,
        is_mock=mock_mode,
    )

    activity_logger.log_action(
        session,
        agent_name="linkedin_networking",
        task_description=f"Generated {request.message_type} LinkedIn draft for {recruiter.name}",
        execution_status="success",
        input_reference=recruiter.id,
        output_summary=(
            f"networking_id={record.id}, mode={generated.generation_mode}, chars={generated.char_count}"
        ),
    )
    return record, generated
