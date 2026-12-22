"""Company Intelligence Agent pipeline (Milestone 3 Phase 3).

Coordinates:
  pause check -> freshness check -> Tavily/mock search -> source verification ->
  company classification -> NVIDIA/mock extraction -> data-preserving persistence ->
  opportunity linking -> CompanyResearchHistory -> ActivityLogger audit trail.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.models import Company, Opportunity
from app.database.repositories.company_repo import (
    check_duplicate_company,
    create_company,
    link_opportunity_to_company,
    normalize_company_domain,
    update_company,
    update_company_research_status,
)
from app.database.repositories.company_research_repo import save_research_history
from app.logging_system.activity_logger import ActivityLogger
from app.services.company_intelligence.company_extractor import NvidiaCompanyExtractor
from app.services.company_intelligence.mock_provider import (
    DEFAULT_MOCK_COMPANIES,
    extract_mock_company_info,
    get_mock_company_search_results,
)
from app.services.company_intelligence.schemas import (
    CompanyResearchRunResult,
    ExtractedCompanyInfo,
    SourceVerificationResult,
)
from app.services.company_intelligence.source_verifier import verify_company_sources
from app.services.discovery.http_utils import extract_domain
from app.services.discovery.schemas import SearchResult
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
    TavilySearchClient,
)
from app.utils.security import redact_secrets


def _is_fresh(company: Company, *, now_utc: datetime, stale_days: int) -> bool:
    """Return True when a completed company record is within the freshness window."""
    if company.research_status != "completed" or company.last_researched_at is None:
        return False
    ts = company.last_researched_at
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (now_utc - ts) < timedelta(days=max(1, stale_days))


def _merge_preserving_verified(
    existing: Company,
    extracted: ExtractedCompanyInfo,
    verification: SourceVerificationResult,
) -> dict[str, object]:
    """Merge new findings into an existing Company without erasing prior verified fields."""
    updates: dict[str, object] = {}

    def _set_if_nonempty(field: str, new_val: str) -> None:
        if new_val and new_val.strip():
            updates[field] = new_val.strip()

    def _merge_list(field: str, new_items: list[str]) -> None:
        current = list(getattr(existing, field) or [])
        merged = list(dict.fromkeys([*current, *(x.strip() for x in new_items if str(x).strip())]))
        if merged != current:
            updates[field] = merged

    _set_if_nonempty("website_url", verification.official_website_url or extracted.website_url)
    _set_if_nonempty("careers_url", verification.official_careers_url or extracted.careers_url)
    if verification.verified_domain and not existing.domain:
        updates["domain"] = verification.verified_domain

    if extracted.organization_category != "unknown":
        updates["organization_category"] = extracted.organization_category

    _set_if_nonempty("primary_products", extracted.primary_products)
    _set_if_nonempty("ai_ml_activities", extracted.ai_ml_activities)
    _set_if_nonempty("research_activities", extracted.research_activities)
    _set_if_nonempty("headquarters_location", extracted.headquarters_location)
    _set_if_nonempty("recruitment_info", extracted.recruitment_info)
    _set_if_nonempty("internship_information", extracted.internship_information)

    _merge_list("technical_domains", extracted.technical_domains)
    _merge_list("relevant_departments", extracted.relevant_departments)
    _merge_list("locations", extracted.locations)
    _merge_list("hiring_signals", extracted.hiring_signals)
    _merge_list("source_urls", verification.all_source_urls or extracted.source_urls)

    # Preserve confirmed availability if a partial refresh finds nothing new
    if extracted.internship_availability != "unknown" or existing.internship_availability == "unknown":
        if not (
            existing.internship_availability == "confirmed_available"
            and extracted.internship_availability in ("unknown", "no_current_opening_found")
            and extracted.extraction_method == "heuristic_fallback"
        ):
            updates["internship_availability"] = extracted.internship_availability
    updates["internship_last_checked_at"] = datetime.now(timezone.utc)

    # Never downgrade an already-verified company on a partial/heuristic refresh
    rank = {"verified": 3, "partially_verified": 2, "needs_verification": 1, "unverified": 0}
    if rank.get(verification.verification_status, 0) >= rank.get(existing.verification_status, 0):
        updates["verification_status"] = verification.verification_status

    return updates


def _link_matching_opportunities(session: Session, company: Company) -> int:
    """Safely associate unlinked Opportunity rows matching this company's name or domain."""
    unlinked = list(
        session.scalars(
            select(Opportunity).where(Opportunity.company_id.is_(None))
        ).all()
    )
    linked = 0
    comp_name_norm = company.name.strip().lower()
    comp_domain = (company.domain or "").strip().lower()
    for opp in unlinked:
        opp_name = (opp.company_name or "").strip().lower()
        opp_domain = extract_domain(opp.official_apply_url or opp.source_url)
        if (opp_name and opp_name == comp_name_norm) or (
            comp_domain and opp_domain and (opp_domain == comp_domain or opp_domain.endswith(f".{comp_domain}"))
        ):
            if link_opportunity_to_company(session, opp.id, company.id) is not None:
                linked += 1
    return linked


class CompanyIntelligenceEngine:
    """Orchestrates evidence-grounded company research with freshness caching & audit logging."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        tavily_client: TavilySearchClient | None = None,
        extractor: NvidiaCompanyExtractor | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._tavily = tavily_client
        self._extractor = extractor
        self._logger = activity_logger or ActivityLogger()

    def research_companies(
        self,
        session: Session,
        company_names: list[str] | None = None,
        *,
        mode: Literal["live", "mock"] = "live",
        max_results_per_query: int = 5,
        force_refresh: bool = False,
        ignore_pause: bool = False,
    ) -> CompanyResearchRunResult:
        """Research one or more organizations and persist grounded intelligence."""
        run_id = f"crun_{uuid.uuid4().hex[:12]}"
        targets = [n.strip() for n in (company_names or []) if n and n.strip()]
        if not targets and mode == "mock":
            targets = list(DEFAULT_MOCK_COMPANIES)

        result = CompanyResearchRunResult(
            mode=mode,
            research_run_id=run_id,
            targets_requested=targets,
        )
        secrets = self._settings.configured_secrets()

        if not ignore_pause and is_system_paused(session):
            result.paused = True
            exec_row = self._logger.log_action(
                session,
                agent_name="company_intelligence",
                task_description=f"Skipped company research ({mode} mode): system is paused",
                execution_status="skipped",
                output_summary="No external calls executed while system_paused=true.",
            )
            result.execution_id = exec_row.id
            return result

        if not targets:
            exec_row = self._logger.log_action(
                session,
                agent_name="company_intelligence",
                task_description="Company research skipped: no target companies provided",
                execution_status="skipped",
                output_summary="0 targets requested.",
            )
            result.execution_id = exec_row.id
            return result

        tavily: TavilySearchClient | None = self._tavily
        extractor: NvidiaCompanyExtractor | None = self._extractor

        if mode == "live":
            if tavily is None:
                if not (self._settings.tavily_api_key or "").strip():
                    err_msg = "TAVILY_API_KEY is not configured. Live company research aborted."
                    result.errors.append(err_msg)
                    exec_row = self._logger.log_action(
                        session,
                        agent_name="company_intelligence",
                        task_description="Live company research aborted: missing TAVILY_API_KEY",
                        execution_status="failed",
                        error_details=err_msg,
                    )
                    self._logger.log_error(
                        session,
                        component="company_intelligence.tavily",
                        message=err_msg,
                        error_type="MissingCredentialError",
                        execution_id=exec_row.id,
                    )
                    result.execution_id = exec_row.id
                    return result
                tavily = TavilySearchClient(
                    self._settings.tavily_api_key,
                    timeout_sec=self._settings.discovery_timeout_sec,
                    max_retries=self._settings.discovery_max_retries,
                    min_interval_sec=self._settings.discovery_min_request_interval_sec,
                )

            if extractor is None:
                if not (self._settings.nvidia_api_key or "").strip():
                    err_msg = "NVIDIA_API_KEY is not configured. Live company research aborted."
                    result.errors.append(err_msg)
                    exec_row = self._logger.log_action(
                        session,
                        agent_name="company_intelligence",
                        task_description="Live company research aborted: missing NVIDIA_API_KEY",
                        execution_status="failed",
                        error_details=err_msg,
                    )
                    self._logger.log_error(
                        session,
                        component="company_intelligence.nvidia",
                        message=err_msg,
                        error_type="MissingCredentialError",
                        execution_id=exec_row.id,
                    )
                    result.execution_id = exec_row.id
                    return result
                extractor = NvidiaCompanyExtractor(
                    self._settings.nvidia_api_key,
                    base_url=self._settings.nvidia_base_url,
                    model=self._settings.nvidia_model,
                    timeout_sec=self._settings.discovery_timeout_sec,
                    max_retries=self._settings.discovery_max_retries,
                    min_interval_sec=self._settings.discovery_min_request_interval_sec,
                )

        now_utc = datetime.now(timezone.utc)
        for company_name in targets:
            existing = check_duplicate_company(session, name=company_name)
            if existing is not None and not force_refresh and _is_fresh(
                existing, now_utc=now_utc, stale_days=self._settings.discovery_stale_days
            ):
                result.companies_skipped_fresh += 1
                result.company_ids.append(existing.id)
                continue

            try:
                if mode == "mock":
                    hits = get_mock_company_search_results(company_name)
                else:
                    assert tavily is not None
                    queries = [
                        f'"{company_name}" official website AI ML research India',
                        f'"{company_name}" careers internships summer 2027 India',
                    ]
                    hits = []
                    seen_urls: set[str] = set()
                    for q in queries:
                        for h in tavily.search(q, max_results=max_results_per_query):
                            if h.url not in seen_urls:
                                seen_urls.add(h.url)
                                hits.append(h)

                if not hits:
                    msg = f"No search results found for '{company_name}'."
                    result.companies_failed += 1
                    result.errors.append(msg)
                    if existing is not None:
                        # Preserve verified fields and DO NOT overwrite last_researched_at!
                        update_company_research_status(
                            session,
                            existing.id,
                            research_status="failed",
                            last_error=msg,
                        )
                    save_research_history(
                        session,
                        company_id=existing.id if existing else None,
                        research_run_id=run_id,
                        research_type="refresh" if existing else "initial_profile",
                        research_status="failed",
                        source_urls=[],
                        findings_summary=msg,
                        verification_status="needs_verification",
                        metadata={"mode": mode, "target": company_name},
                    )
                    continue

                if mode == "mock":
                    extracted = extract_mock_company_info(company_name, hits)
                else:
                    assert extractor is not None
                    extracted = extractor.extract(company_name, hits)

                verification = verify_company_sources(
                    company_name=company_name,
                    search_results=hits,
                    candidate_website_url=extracted.website_url,
                    candidate_careers_url=extracted.careers_url,
                    is_mock=(mode == "mock"),
                )

                final_website = verification.official_website_url or extracted.website_url
                final_careers = verification.official_careers_url or extracted.careers_url
                final_domain = normalize_company_domain(
                    verification.verified_domain or final_website or final_careers
                )

                # Re-check duplicate by verified domain if name check missed it
                if existing is None and final_domain:
                    existing = check_duplicate_company(session, domain=final_domain)

                if existing is None:
                    comp = create_company(
                        session,
                        name=extracted.name or company_name,
                        website_url=final_website,
                        careers_url=final_careers,
                        domain=final_domain,
                        organization_category=extracted.organization_category,
                        verification_status=verification.verification_status,
                        internship_availability=extracted.internship_availability,
                        internship_information=extracted.internship_information,
                        internship_last_checked_at=now_utc,
                        primary_products=extracted.primary_products,
                        ai_ml_activities=extracted.ai_ml_activities,
                        research_activities=extracted.research_activities,
                        technical_domains=extracted.technical_domains,
                        relevant_departments=extracted.relevant_departments,
                        locations=extracted.locations,
                        headquarters_location=extracted.headquarters_location,
                        recruitment_info=extracted.recruitment_info,
                        hiring_signals=extracted.hiring_signals,
                        source_urls=verification.all_source_urls or extracted.source_urls,
                        research_status="completed",
                        last_researched_at=now_utc,
                    )
                    result.companies_created += 1
                    r_type = "initial_profile"
                else:
                    updates = _merge_preserving_verified(existing, extracted, verification)
                    update_company(session, existing.id, updates)
                    comp = update_company_research_status(
                        session,
                        existing.id,
                        research_status="completed",
                        last_error="",
                        researched_at=now_utc,
                        increment_version=True,
                    )
                    assert comp is not None
                    result.companies_updated += 1
                    r_type = "refresh"

                result.company_ids.append(comp.id)
                result.opportunities_linked += _link_matching_opportunities(session, comp)

                summary_parts = [
                    f"category={comp.organization_category}",
                    f"verification={comp.verification_status}",
                    f"internship={comp.internship_availability}",
                    f"method={extracted.extraction_method}",
                ]
                if extracted.uncertainty_flags or verification.notes:
                    summary_parts.append(
                        "notes=" + "; ".join([*verification.notes, *extracted.uncertainty_flags])[:400]
                    )

                save_research_history(
                    session,
                    company_id=comp.id,
                    research_run_id=run_id,
                    research_type=r_type,
                    research_status="completed",
                    source_urls=verification.all_source_urls or extracted.source_urls,
                    findings_summary=" | ".join(summary_parts),
                    verification_status=verification.verification_status,
                    researched_at=now_utc,
                    metadata={
                        "mode": mode,
                        "extraction_method": extracted.extraction_method,
                        "institutional_hint": verification.institutional_hint,
                        "conflicting_domains": verification.conflicting_domains_detected,
                    },
                )

            except (MissingCredentialError, DiscoveryClientError, ValueError) as exc:
                safe_err = redact_secrets(str(exc), secrets)
                result.companies_failed += 1
                result.errors.append(f"Research failed for '{company_name}': {safe_err}")
                if existing is not None:
                    update_company_research_status(
                        session,
                        existing.id,
                        research_status="failed",
                        last_error=safe_err,
                    )
                save_research_history(
                    session,
                    company_id=existing.id if existing else None,
                    research_run_id=run_id,
                    research_type="refresh" if existing else "initial_profile",
                    research_status="failed",
                    source_urls=[],
                    findings_summary=safe_err,
                    verification_status="needs_verification",
                    metadata={"mode": mode, "target": company_name},
                )
                self._logger.log_error(
                    session,
                    component="company_intelligence.pipeline",
                    message=safe_err,
                    exc=exc,
                )

        exec_status = "success"
        if result.errors and (result.companies_created + result.companies_updated) == 0:
            exec_status = "failed"
        elif result.errors:
            exec_status = "partial"

        summary = (
            f"mode={mode} targets={len(targets)} created={result.companies_created} "
            f"updated={result.companies_updated} skipped_fresh={result.companies_skipped_fresh} "
            f"failed={result.companies_failed} linked_opps={result.opportunities_linked}"
        )
        exec_row = self._logger.log_action(
            session,
            agent_name="company_intelligence",
            task_description=f"Executed company intelligence run ({mode} mode)",
            execution_status=exec_status,
            input_reference=", ".join(targets[:5]),
            output_summary=summary,
            error_details=" | ".join(result.errors)[:1000],
            related_company_id=result.company_ids[0] if len(result.company_ids) == 1 else None,
        )
        result.execution_id = exec_row.id
        return result
