"""Recruiter Research Agent pipeline (Milestone 3 Phase 5).

Coordinates:
  pause check -> target company lookup -> freshness check -> Tavily/mock search ->
  grounded extraction -> verification -> relevance scoring -> collision-safe dedup ->
  Recruiter persistence -> CompanyResearchHistory -> ActivityLogger.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.config.settings import Settings, get_settings
from app.database.models import Company, Opportunity, Recruiter
from app.database.repositories.company_repo import get_company_by_id, list_companies
from app.database.repositories.company_research_repo import (
    get_history_by_company,
    save_research_history,
)
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.recruiter_repo import (
    build_recruiter_dedup_key,
    create_recruiter,
    get_recruiter_by_dedup_key,
    update_recruiter,
)
from app.logging_system.activity_logger import ActivityLogger
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
    TavilySearchClient,
)
from app.services.recruiter_research.mock_provider import (
    extract_mock_recruiters,
    get_mock_recruiter_search_results,
)
from app.services.recruiter_research.recruiter_extractor import NvidiaRecruiterExtractor
from app.services.recruiter_research.role_and_relevance import classify_and_score_recruiter
from app.services.recruiter_research.schemas import (
    ExtractedRecruiterContact,
    RecruiterResearchRunResult,
)
from app.services.recruiter_research.verification import verify_recruiter_contact
from app.utils.security import compute_dedup_key, normalize_url, redact_secrets


def _is_recruiter_research_fresh(
    session: Session,
    company_id: str,
    *,
    now_utc: datetime,
    stale_days: int,
) -> bool:
    """Return True if a completed recruiter_research run exists inside `stale_days`."""
    rows = get_history_by_company(
        session, company_id, research_status="completed", limit=20
    )
    for row in rows:
        if row.research_type != "recruiter_research":
            continue
        ts = row.researched_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if (now_utc - ts) < timedelta(days=max(1, stale_days)):
            return True
    return False


def _match_existing_recruiter(
    session: Session,
    *,
    contact: ExtractedRecruiterContact,
    company_id: str,
) -> tuple[Recruiter | None, bool]:
    """Find an existing matching Recruiter while preventing similar-name collisions.

    Returns `(existing_recruiter_or_None, collision_detected)`.
    Rules:
    - Never merge on name alone.
    - If `public_profile_url` matches (normalized), it is the same profile.
    - If same `(name, company_name)` exists without matching profile URL:
      only treat as same person when `source_url` AND `role` also match;
      otherwise flag `collision_detected=True` so a separate record is preserved.
    """
    if contact.public_profile_url:
        norm_prof = normalize_url(contact.public_profile_url)
        dk = build_recruiter_dedup_key(
            name=contact.name,
            company_name=contact.company_name,
            public_profile_url=norm_prof,
        )
        by_key = get_recruiter_by_dedup_key(session, dk)
        if by_key is not None:
            return by_key, False
        for row in session.scalars(select(Recruiter).where(Recruiter.public_profile_url != "")).all():
            if normalize_url(row.public_profile_url) == norm_prof:
                return row, False

    same_name_rows = list(
        session.scalars(
            select(Recruiter).where(
                Recruiter.company_id == company_id,
                Recruiter.name.ilike(contact.name.strip()),
            )
        ).all()
    )
    if not same_name_rows:
        return None, False

    norm_src = normalize_url(contact.source_url) if contact.source_url else ""
    norm_role = " ".join(contact.role.lower().split())
    for row in same_name_rows:
        row_src = normalize_url(row.source_url) if row.source_url else ""
        row_role = " ".join((row.role or "").lower().split())
        if norm_src and row_src == norm_src and norm_role == row_role:
            return row, False

    # Same name at same company but different profile/source/role -> preserve distinct identity!
    return None, True


def _pick_matching_opportunity_id(session: Session, company_id: str) -> str | None:
    opp = session.scalar(
        select(Opportunity)
        .where(Opportunity.company_id == company_id)
        .order_by(Opportunity.relevance_score.desc())
        .limit(1)
    )
    return opp.id if opp is not None else None


def _profile_to_dict(p: Any) -> dict[str, Any]:
    return {
        "primary_interests": list(p.primary_interests or []),
        "target_window": p.target_window,
    }


class RecruiterResearchEngine:
    """Orchestrates compliant, provenance-grounded public recruiter research."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        tavily_client: TavilySearchClient | None = None,
        extractor: NvidiaRecruiterExtractor | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._tavily = tavily_client
        self._extractor = extractor
        self._logger = activity_logger or ActivityLogger()

    def research_for_companies(
        self,
        session: Session,
        company_ids: list[str] | None = None,
        *,
        mode: Literal["live", "mock"] = "live",
        max_results_per_query: int = 5,
        force_refresh: bool = False,
        ignore_pause: bool = False,
    ) -> RecruiterResearchRunResult:
        """Identify publicly available contacts for researched companies."""
        run_id = f"rrun_{uuid.uuid4().hex[:12]}"
        result = RecruiterResearchRunResult(mode=mode, research_run_id=run_id)
        secrets = self._settings.configured_secrets()

        if not ignore_pause and is_system_paused(session):
            result.paused = True
            exec_row = self._logger.log_action(
                session,
                agent_name="recruiter_research",
                task_description=f"Skipped recruiter research ({mode} mode): system is paused",
                execution_status="skipped",
                output_summary="No external calls executed while system_paused=true.",
            )
            result.execution_id = exec_row.id
            return result

        if company_ids is not None:
            companies = [c for cid in company_ids if (c := get_company_by_id(session, cid)) is not None]
        else:
            companies = list_companies(session, limit=200)

        result.companies_targeted = [c.name for c in companies]
        if not companies:
            exec_row = self._logger.log_action(
                session,
                agent_name="recruiter_research",
                task_description="Recruiter research skipped: no target companies found",
                execution_status="skipped",
                output_summary="0 companies targeted.",
            )
            result.execution_id = exec_row.id
            return result

        tavily = self._tavily
        extractor = self._extractor
        if mode == "live":
            if tavily is None:
                if not (self._settings.tavily_api_key or "").strip():
                    err_msg = "TAVILY_API_KEY is not configured. Live recruiter research aborted."
                    result.errors.append(err_msg)
                    exec_row = self._logger.log_action(
                        session,
                        agent_name="recruiter_research",
                        task_description="Live recruiter research aborted: missing TAVILY_API_KEY",
                        execution_status="failed",
                        error_details=err_msg,
                    )
                    self._logger.log_error(
                        session,
                        component="recruiter_research.tavily",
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
                    err_msg = "NVIDIA_API_KEY is not configured. Live recruiter research aborted."
                    result.errors.append(err_msg)
                    exec_row = self._logger.log_action(
                        session,
                        agent_name="recruiter_research",
                        task_description="Live recruiter research aborted: missing NVIDIA_API_KEY",
                        execution_status="failed",
                        error_details=err_msg,
                    )
                    self._logger.log_error(
                        session,
                        component="recruiter_research.nvidia",
                        message=err_msg,
                        error_type="MissingCredentialError",
                        execution_id=exec_row.id,
                    )
                    result.execution_id = exec_row.id
                    return result
                extractor = NvidiaRecruiterExtractor(
                    self._settings.nvidia_api_key,
                    base_url=self._settings.nvidia_base_url,
                    model=self._settings.nvidia_model,
                    timeout_sec=self._settings.discovery_timeout_sec,
                    max_retries=self._settings.discovery_max_retries,
                    min_interval_sec=self._settings.discovery_min_request_interval_sec,
                )

        profile = _profile_to_dict(get_profile(session))
        now_utc = datetime.now(timezone.utc)

        for comp in companies:
            if not force_refresh and _is_recruiter_research_fresh(
                session, comp.id, now_utc=now_utc, stale_days=self._settings.discovery_stale_days
            ):
                result.companies_skipped_fresh += 1
                continue

            try:
                if mode == "mock":
                    hits = get_mock_recruiter_search_results(comp.name)
                    contacts = extract_mock_recruiters(comp.name, hits)
                else:
                    assert tavily is not None and extractor is not None
                    queries = [
                        f'"{comp.name}" ("technical recruiter" OR "talent acquisition" OR "university hiring" OR "internship coordinator")',
                        f'"{comp.name}" ("AI/ML lead" OR "engineering manager" OR "research team") team leadership',
                    ]
                    hits = []
                    seen_urls: set[str] = set()
                    for q in queries:
                        for h in tavily.search(
                            q,
                            max_results=max_results_per_query,
                            exclude_domains=["linkedin.com", "instagram.com", "facebook.com"],
                        ):
                            if h.url not in seen_urls:
                                seen_urls.add(h.url)
                                hits.append(h)
                    contacts = extractor.extract(comp.name, hits) if hits else []

                opp_id = _pick_matching_opportunity_id(session, comp.id)
                source_urls = [h.url for h in hits]
                created_for_co = 0
                updated_for_co = 0

                for contact in contacts:
                    result.contacts_extracted += 1
                    ver = verify_recruiter_contact(
                        contact=contact,
                        target_company_name=comp.name,
                        target_company_domain=comp.domain,
                        is_mock=(mode == "mock"),
                    )
                    rel = classify_and_score_recruiter(
                        contact=contact,
                        verification=ver,
                        profile=profile,
                    )
                    notes_str = " | ".join(ver.notes)
                    existing, collision = _match_existing_recruiter(
                        session, contact=contact, company_id=comp.id
                    )

                    if existing is not None:
                        # Duplicate across runs: update only if verification doesn't downgrade
                        rank = {"verified": 3, "partially_verified": 2, "needs_verification": 1, "unverified": 0}
                        new_ver = (
                            ver.verification_status
                            if rank.get(ver.verification_status, 0) >= rank.get(existing.verification_status, 0)
                            else existing.verification_status
                        )
                        if (
                            existing.role == contact.role
                            and existing.verification_status == new_ver
                            and existing.relevance_score == rel.relevance_score
                        ):
                            result.duplicates_skipped += 1
                            continue

                        update_recruiter(
                            session,
                            existing.id,
                            {
                                "role": contact.role or existing.role,
                                "public_profile_url": contact.public_profile_url or existing.public_profile_url,
                                "source_url": contact.source_url or existing.source_url,
                                "public_email": contact.public_email or existing.public_email,
                                "verification_status": new_ver,
                                "relevance_score": rel.relevance_score,
                                "relevance_note": rel.relevance_note,
                                "last_researched_at": now_utc,
                                "research_notes": notes_str,
                            },
                        )
                        updated_for_co += 1
                        result.recruiters_updated += 1
                        result.recruiter_ids.append(existing.id)
                    else:
                        if collision:
                            result.collisions_preserved += 1
                            # Disambiguate dedup_key with role + source_url so distinct same-name people persist
                            custom_dk = compute_dedup_key(
                                "recruiter_distinct",
                                contact.name,
                                comp.id,
                                contact.role,
                                contact.source_url,
                                contact.public_profile_url,
                            )
                            rec = Recruiter(
                                dedup_key=custom_dk,
                                company_id=comp.id,
                                opportunity_id=opp_id,
                                name=contact.name,
                                role=contact.role,
                                company_name=comp.name,
                                public_profile_url=contact.public_profile_url,
                                source_url=contact.source_url,
                                public_email=contact.public_email,
                                relevance_note=rel.relevance_note,
                                verification_status=ver.verification_status,
                                relevance_score=rel.relevance_score,
                                last_researched_at=now_utc,
                                research_notes=notes_str,
                                source_note="Disambiguated same-name contact preserved separately.",
                            )
                            session.add(rec)
                            session.flush()
                        else:
                            rec = create_recruiter(
                                session,
                                name=contact.name,
                                role=contact.role,
                                company_name=comp.name,
                                company_id=comp.id,
                                opportunity_id=opp_id,
                                public_profile_url=contact.public_profile_url,
                                source_url=contact.source_url,
                                public_email=contact.public_email,
                                verification_status=ver.verification_status,
                                relevance_score=rel.relevance_score,
                                relevance_note=rel.relevance_note,
                                last_researched_at=now_utc,
                                research_notes=notes_str,
                                source_note=f"Discovered via {mode} recruiter research",
                            )
                        created_for_co += 1
                        result.recruiters_created += 1
                        result.recruiter_ids.append(rec.id)

                save_research_history(
                    session,
                    company_id=comp.id,
                    research_run_id=run_id,
                    research_type="recruiter_research",
                    research_status="completed",
                    source_urls=source_urls,
                    findings_summary=(
                        f"Extracted {len(contacts)} public contact(s): "
                        f"created={created_for_co}, updated={updated_for_co}."
                    ),
                    verification_status="unverified" if mode == "mock" else "partially_verified",
                    researched_at=now_utc,
                    metadata={"mode": mode, "contacts_found": len(contacts)},
                )

            except (MissingCredentialError, DiscoveryClientError, ValueError) as exc:
                safe_err = redact_secrets(str(exc), secrets)
                result.errors.append(f"Recruiter research failed for '{comp.name}': {safe_err}")
                save_research_history(
                    session,
                    company_id=comp.id,
                    research_run_id=run_id,
                    research_type="recruiter_research",
                    research_status="failed",
                    source_urls=[],
                    findings_summary=safe_err,
                    verification_status="needs_verification",
                    researched_at=now_utc,
                    metadata={"mode": mode},
                )
                self._logger.log_error(
                    session,
                    component="recruiter_research.pipeline",
                    message=safe_err,
                    exc=exc,
                )

        status = "success"
        if result.errors and (result.recruiters_created + result.recruiters_updated) == 0:
            status = "failed"
        elif result.errors:
            status = "partial"

        exec_row = self._logger.log_action(
            session,
            agent_name="recruiter_research",
            task_description=f"Executed recruiter research run ({mode} mode)",
            execution_status=status,
            input_reference=", ".join(result.companies_targeted[:5]),
            output_summary=(
                f"mode={mode} companies={len(companies)} extracted={result.contacts_extracted} "
                f"created={result.recruiters_created} updated={result.recruiters_updated} "
                f"skipped_dup={result.duplicates_skipped} collisions={result.collisions_preserved}"
            ),
            error_details=" | ".join(result.errors)[:1000],
        )
        result.execution_id = exec_row.id
        return result
