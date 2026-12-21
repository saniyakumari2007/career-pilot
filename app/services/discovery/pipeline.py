"""End-to-end Internship Discovery Engine pipeline (Milestone 2).

Coordinates:
  pause check -> Tavily / mock search -> career-page classification ->
  NVIDIA / mock extraction -> eligibility check -> freshness check ->
  weighted scoring -> URL normalization & deduplication ->
  persistent DB save -> ActivityLogger audit trail.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.repositories.opportunity_repo import (
    find_existing_duplicate,
    save_discovered_opportunity,
)
from app.database.repositories.profile_repo import get_profile
from app.logging_system.activity_logger import ActivityLogger
from app.services.discovery.career_page_finder import classify_career_source
from app.services.discovery.deduplication import (
    build_opportunity_dedup_key,
    canonicalize_opportunity_url,
)
from app.services.discovery.eligibility import evaluate_eligibility
from app.services.discovery.freshness import assess_freshness
from app.services.discovery.mock_provider import (
    extract_mock_opportunity,
    get_mock_search_results,
)
from app.services.discovery.nvidia_extractor import NvidiaOpportunityExtractor
from app.services.discovery.schemas import (
    CareerPageCandidate,
    DiscoveryRunResult,
    ExtractedOpportunity,
    ProcessedOpportunity,
    SearchResult,
    VerificationStatus,
)
from app.services.discovery.scoring import score_opportunity
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
    TavilySearchClient,
)
from app.utils.security import redact_secrets


def build_default_discovery_queries(profile: dict[str, Any]) -> list[str]:
    """Generate targeted search queries strictly from the active user profile."""
    window = str(profile.get("target_window") or "May June 2027").replace("–", " ")
    interests = [str(i) for i in (profile.get("primary_interests") or [])][:4]
    interest_clause = " OR ".join(f'"{i}"' for i in interests) if interests else '"Generative AI" OR "AI/ML"'
    return [
        f"internship ({interest_clause}) Noida OR \"Delhi NCR\" {window} careers",
        f"summer research internship AI LLM RAG India IIT IIIT NIT {window}",
        f"paid remote India internship \"Generative AI\" OR \"Agentic AI\" OR \"Python\" {window}",
    ]


def _determine_verification_status(
    *,
    is_mock: bool,
    source_candidate: CareerPageCandidate | None,
    extracted: ExtractedOpportunity,
    eligibility_status: str,
) -> VerificationStatus:
    """Distinguish verified official records from extracted-but-unverified entries."""
    if is_mock:
        return "unverified"
    if extracted.extraction_method == "heuristic_fallback":
        return "needs_verification"
    is_official = bool(source_candidate and source_candidate.is_official)
    has_missing_core = (
        extracted.deadline is None
        or extracted.stipend is None
        or not extracted.duration
        or eligibility_status == "needs_verification"
    )
    if is_official and not has_missing_core:
        return "verified"
    if is_official and has_missing_core:
        return "partially_verified"
    return "needs_verification"


def _profile_to_dict(profile_obj: Any) -> dict[str, Any]:
    return {
        "full_name": profile_obj.full_name,
        "degree": profile_obj.degree,
        "university": profile_obj.university,
        "academic_year": profile_obj.academic_year,
        "cgpa": profile_obj.cgpa,
        "primary_interests": list(profile_obj.primary_interests or []),
        "target_window": profile_obj.target_window,
        "preferred_duration": profile_obj.preferred_duration,
        "location_priorities": list(profile_obj.location_priorities or []),
        "paid_preferred": bool(profile_obj.paid_preferred),
    }


def evaluate_extracted_opportunity(
    *,
    extracted: ExtractedOpportunity,
    source_result: SearchResult,
    profile: dict[str, Any],
    today: date | None = None,
    stale_after_days: int = 14,
    expiring_soon_days: int = 7,
) -> ProcessedOpportunity:
    """Run eligibility, freshness, scoring, verification, and dedup hashing on an extracted item."""
    now_utc = datetime.now(timezone.utc)
    ref_today = today or now_utc.date()

    career_candidate = classify_career_source(source_result.url, source_result.title)
    eligibility = evaluate_eligibility(
        eligibility_text=extracted.eligibility_text,
        description=extracted.description,
        location=extracted.location,
        profile=profile,
    )
    freshness = assess_freshness(
        deadline=extracted.deadline,
        last_checked_at=now_utc,
        today=ref_today,
        stale_after_days=stale_after_days,
        expiring_soon_days=expiring_soon_days,
    )
    breakdown = score_opportunity(
        company_name=extracted.company_name,
        position=extracted.position,
        description=extracted.description,
        required_skills=extracted.required_skills,
        source_url=source_result.url,
        duration=extracted.duration,
        start_window_hint=extracted.start_window_hint,
        location=extracted.location,
        work_mode=extracted.work_mode,
        stipend=extracted.stipend,
        is_paid=extracted.is_paid,
        deadline=extracted.deadline,
        eligibility=eligibility,
        freshness=freshness,
        profile=profile,
    )
    verification_status = _determine_verification_status(
        is_mock=source_result.is_mock,
        source_candidate=career_candidate,
        extracted=extracted,
        eligibility_status=eligibility.status,
    )

    notes_parts: list[str] = list(extracted.uncertainty_flags)
    if career_candidate and not career_candidate.is_official and not source_result.is_mock:
        notes_parts.append(f"Source classification: {career_candidate.category} ({career_candidate.reason})")
    if eligibility.reasons:
        notes_parts.append(f"Eligibility ({eligibility.status}): {' '.join(eligibility.reasons)}")
    if freshness.is_expired:
        notes_parts.append(f"EXPIRED: {freshness.note}")

    apply_url = canonicalize_opportunity_url(extracted.official_apply_url) if extracted.official_apply_url else ""
    source_url = source_result.url  # Preserve original source URL verbatim

    dedup_key = build_opportunity_dedup_key(
        extracted.company_name,
        extracted.position,
        official_apply_url=apply_url,
        source_url=source_url,
    )

    return ProcessedOpportunity(
        dedup_key=dedup_key,
        company_name=extracted.company_name or "Unknown",
        position=extracted.position or "Unknown",
        description=extracted.description or "",
        official_apply_url=apply_url,
        source_url=source_url,
        discovered_at=now_utc,
        deadline=extracted.deadline,
        duration=extracted.duration or "Unknown",
        stipend=extracted.stipend or "Unknown",
        is_paid=extracted.is_paid,
        location=extracted.location or "Unknown",
        work_mode=extracted.work_mode or "Unknown",
        eligibility_text=extracted.eligibility_text or "",
        eligibility_status=eligibility.status,
        required_skills=extracted.required_skills,
        relevance_score=breakdown.total,
        score_breakdown=breakdown.as_dict(),
        verification_status=verification_status,
        uncertainty_notes=" | ".join(dict.fromkeys(p.strip() for p in notes_parts if p.strip())),
        freshness=freshness,
    )


class InternshipDiscoveryEngine:
    """Orchestrates Milestone 2 internship discovery with safety & audit logging."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        tavily_client: TavilySearchClient | None = None,
        extractor: NvidiaOpportunityExtractor | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._tavily = tavily_client
        self._extractor = extractor
        self._logger = activity_logger or ActivityLogger()

    def run(
        self,
        session: Session,
        *,
        queries: list[str] | None = None,
        mode: Literal["live", "mock"] = "live",
        max_results_per_query: int = 5,
        today: date | None = None,
        ignore_pause: bool = False,
    ) -> DiscoveryRunResult:
        """Execute a discovery run and persist all unique opportunities & audit logs."""
        result = DiscoveryRunResult(mode=mode)
        secrets = self._settings.configured_secrets()

        if not ignore_pause and is_system_paused(session):
            result.paused = True
            exec_row = self._logger.log_action(
                session,
                agent_name="internship_discovery",
                task_description=f"Skipped discovery run ({mode} mode): system is paused",
                execution_status="skipped",
                output_summary="No searches executed while system_paused=true.",
            )
            result.execution_id = exec_row.id
            return result

        profile_row = get_profile(session)
        profile = _profile_to_dict(profile_row)
        active_queries = [q.strip() for q in (queries or build_default_discovery_queries(profile)) if q.strip()]
        result.queries_executed = active_queries

        # Acquire raw search hits (strictly NO silent fallback from live -> mock!)
        search_hits: list[SearchResult] = []
        if mode == "mock":
            search_hits = get_mock_search_results(today=today)
            result.search_results_received = len(search_hits)
        else:
            tavily = self._tavily or TavilySearchClient(
                self._settings.tavily_api_key,
                timeout_sec=self._settings.discovery_timeout_sec,
                max_retries=self._settings.discovery_max_retries,
                min_interval_sec=self._settings.discovery_min_request_interval_sec,
            )
            extractor = self._extractor or NvidiaOpportunityExtractor(
                self._settings.nvidia_api_key,
                base_url=self._settings.nvidia_base_url,
                model=self._settings.nvidia_model,
                timeout_sec=self._settings.discovery_timeout_sec,
                max_retries=self._settings.discovery_max_retries,
                min_interval_sec=self._settings.discovery_min_request_interval_sec,
            )

            # Fail loudly and early if required live credentials are missing.
            if not self._tavily and not (self._settings.tavily_api_key or "").strip():
                err_msg = "TAVILY_API_KEY is not configured. Live discovery aborted."
                result.errors.append(err_msg)
                exec_row = self._logger.log_action(
                    session,
                    agent_name="internship_discovery",
                    task_description="Live discovery aborted: missing TAVILY_API_KEY",
                    execution_status="failed",
                    error_details=err_msg,
                )
                self._logger.log_error(
                    session,
                    component="internship_discovery.tavily",
                    message=err_msg,
                    error_type="MissingCredentialError",
                    execution_id=exec_row.id,
                )
                result.execution_id = exec_row.id
                return result

            if not self._extractor and not (self._settings.nvidia_api_key or "").strip():
                err_msg = "NVIDIA_API_KEY is not configured. Live discovery aborted."
                result.errors.append(err_msg)
                exec_row = self._logger.log_action(
                    session,
                    agent_name="internship_discovery",
                    task_description="Live discovery aborted: missing NVIDIA_API_KEY",
                    execution_status="failed",
                    error_details=err_msg,
                )
                self._logger.log_error(
                    session,
                    component="internship_discovery.nvidia",
                    message=err_msg,
                    error_type="MissingCredentialError",
                    execution_id=exec_row.id,
                )
                result.execution_id = exec_row.id
                return result

            for query in active_queries:
                try:
                    hits = tavily.search(query, max_results=max_results_per_query)
                    search_hits.extend(hits)
                except (MissingCredentialError, DiscoveryClientError) as exc:
                    safe_err = redact_secrets(str(exc), secrets)
                    result.errors.append(f"Query failed ({query[:60]}): {safe_err}")
                    self._logger.log_error(
                        session,
                        component="internship_discovery.tavily",
                        message=safe_err,
                        exc=exc,
                    )

            result.search_results_received = len(search_hits)
            self._extractor = extractor

        # Deduplicate raw search URLs within this single run
        seen_urls: set[str] = set()
        unique_hits: list[SearchResult] = []
        for hit in search_hits:
            norm = canonicalize_opportunity_url(hit.url)
            if norm in seen_urls:
                result.duplicates_skipped += 1
                continue
            seen_urls.add(norm)
            unique_hits.append(hit)

        for hit in unique_hits:
            candidate = classify_career_source(hit.url, hit.title)
            if candidate and candidate.is_official:
                result.career_pages_identified += 1

            try:
                if mode == "mock":
                    extracted = extract_mock_opportunity(hit, today=today)
                else:
                    assert self._extractor is not None
                    extracted = self._extractor.extract(hit)
            except (MissingCredentialError, DiscoveryClientError) as exc:
                safe_err = redact_secrets(str(exc), secrets)
                result.errors.append(f"Extraction failed ({hit.url[:80]}): {safe_err}")
                self._logger.log_error(
                    session,
                    component="internship_discovery.nvidia",
                    message=safe_err,
                    exc=exc,
                )
                continue

            if not extracted.is_internship:
                result.non_internships_skipped += 1
                continue

            result.opportunities_extracted += 1
            processed = evaluate_extracted_opportunity(
                extracted=extracted,
                source_result=hit,
                profile=profile,
                today=today,
                stale_after_days=self._settings.discovery_stale_days,
                expiring_soon_days=self._settings.discovery_expiring_soon_days,
            )
            if processed.freshness.is_expired:
                result.expired_flagged += 1

            existing = find_existing_duplicate(
                session,
                dedup_key=processed.dedup_key,
                company_name=processed.company_name,
                position=processed.position,
                url=processed.official_apply_url or processed.source_url,
            )
            if existing is not None:
                result.duplicates_skipped += 1
                continue

            saved = save_discovered_opportunity(session, processed)
            result.opportunities_saved += 1
            result.saved_ids.append(saved.id)

        status = "success"
        if result.errors and result.opportunities_saved == 0:
            status = "failed"
        elif result.errors:
            status = "partial"

        summary = (
            f"mode={mode} queries={len(active_queries)} results={result.search_results_received} "
            f"saved={result.opportunities_saved} duplicates={result.duplicates_skipped} "
            f"expired={result.expired_flagged} errors={len(result.errors)}"
        )
        exec_row = self._logger.log_action(
            session,
            agent_name="internship_discovery",
            task_description=f"Executed internship discovery run ({mode} mode)",
            execution_status=status,
            input_reference="; ".join(q[:80] for q in active_queries[:3]),
            output_summary=summary,
            error_details=" | ".join(result.errors)[:1000],
        )
        result.execution_id = exec_row.id
        return result
