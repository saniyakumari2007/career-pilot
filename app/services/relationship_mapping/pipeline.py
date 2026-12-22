"""Recruiter-Company & Opportunity Relationship Mapping Pipeline (Milestone 3 Phase 6)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator import is_system_paused
from app.database.models import Company, Opportunity, Recruiter
from app.database.repositories.company_repo import (
    link_opportunity_to_company,
    list_companies,
)
from app.database.repositories.recruiter_repo import get_recruiters_by_company
from app.database.repositories.relationship_repo import (
    get_link_by_pair,
    upsert_relationship_link,
)
from app.logging_system.activity_logger import ActivityLogger
from app.services.discovery.http_utils import extract_domain
from app.services.relationship_mapping.matcher import (
    evaluate_recruiter_opportunity_match,
    match_domain_exact,
    normalize_company_name,
)
from app.services.relationship_mapping.schemas import RelationshipMappingRunResult


def _recruiter_to_dict(r: Recruiter) -> dict[str, Any]:
    return {
        "id": r.id,
        "company_id": r.company_id,
        "name": r.name,
        "role": r.role,
        "company_name": r.company_name,
        "public_profile_url": r.public_profile_url,
        "source_url": r.source_url,
        "verification_status": r.verification_status,
        "relevance_note": r.relevance_note,
        "research_notes": r.research_notes,
    }


def _opportunity_to_dict(o: Opportunity) -> dict[str, Any]:
    return {
        "id": o.id,
        "company_id": o.company_id,
        "company_name": o.company_name,
        "position": o.position,
        "description": o.description,
        "required_skills": list(o.required_skills or []),
        "official_apply_url": o.official_apply_url,
        "source_url": o.source_url,
    }


def backfill_opportunity_company_links(
    session: Session,
    companies: list[Company],
) -> tuple[int, int]:
    """Safely link unlinked Opportunity rows (`company_id IS NULL`) using exact domain/name.

    Returns `(linked_count, ambiguous_skipped_count)`.
    Never overwrites an existing `company_id` and never matches on partial substrings.
    """
    unlinked = list(
        session.scalars(select(Opportunity).where(Opportunity.company_id.is_(None))).all()
    )
    if not unlinked or not companies:
        return 0, 0

    linked = 0
    ambiguous = 0
    for opp in unlinked:
        opp_domain = extract_domain(opp.official_apply_url or opp.source_url)
        opp_name_norm = normalize_company_name(opp.company_name)

        domain_matches = [
            c for c in companies if c.domain and opp_domain and match_domain_exact(opp_domain, c.domain)
        ]
        if len(domain_matches) == 1:
            if link_opportunity_to_company(session, opp.id, domain_matches[0].id) is not None:
                linked += 1
            continue
        if len(domain_matches) > 1:
            ambiguous += 1
            continue

        if opp_name_norm:
            name_matches = [
                c for c in companies if normalize_company_name(c.name) == opp_name_norm
            ]
            if len(name_matches) == 1:
                if link_opportunity_to_company(session, opp.id, name_matches[0].id) is not None:
                    linked += 1
            elif len(name_matches) > 1:
                ambiguous += 1

    return linked, ambiguous


class RelationshipMappingEngine:
    """Orchestrates deterministic company-opportunity backfill and recruiter-opportunity links."""

    def __init__(self, *, activity_logger: ActivityLogger | None = None) -> None:
        self._logger = activity_logger or ActivityLogger()

    def run_mapping(
        self,
        session: Session,
        company_ids: list[str] | None = None,
        *,
        ignore_pause: bool = False,
    ) -> RelationshipMappingRunResult:
        """Backfill unlinked opportunities and map company recruiters to relevant opportunities."""
        result = RelationshipMappingRunResult()

        if not ignore_pause and is_system_paused(session):
            result.paused = True
            exec_row = self._logger.log_action(
                session,
                agent_name="relationship_mapping",
                task_description="Skipped relationship mapping: system is paused",
                execution_status="skipped",
                output_summary="No links created while system_paused=true.",
            )
            result.execution_id = exec_row.id
            return result

        all_companies = list_companies(session, limit=500)
        if company_ids is not None:
            id_set = set(company_ids)
            target_companies = [c for c in all_companies if c.id in id_set]
        else:
            target_companies = all_companies

        linked_opps, ambiguous_opps = backfill_opportunity_company_links(session, target_companies)
        result.opportunities_linked_to_companies = linked_opps
        result.ambiguous_opportunities_skipped = ambiguous_opps

        for comp in target_companies:
            recruiters = get_recruiters_by_company(session, comp.id, limit=200)
            opportunities = list(
                session.scalars(
                    select(Opportunity).where(Opportunity.company_id == comp.id)
                ).all()
            )
            if not recruiters or not opportunities:
                continue

            for rec in recruiters:
                rec_dict = _recruiter_to_dict(rec)
                for opp in opportunities:
                    result.pairs_evaluated += 1
                    opp_dict = _opportunity_to_dict(opp)
                    candidate = evaluate_recruiter_opportunity_match(
                        recruiter=rec_dict,
                        opportunity=opp_dict,
                    )
                    if candidate is None:
                        result.excluded_contacts += 1
                        continue

                    existing = get_link_by_pair(session, rec.id, opp.id)
                    if (
                        existing is not None
                        and existing.relationship_type == candidate.relationship_type
                        and existing.confidence_level == candidate.confidence_level
                        and existing.match_score == candidate.match_score
                        and existing.is_confirmed == candidate.is_confirmed
                    ):
                        result.links_unchanged += 1
                        result.link_ids.append(existing.id)
                        continue

                    link, created = upsert_relationship_link(
                        session,
                        recruiter_id=candidate.recruiter_id,
                        opportunity_id=candidate.opportunity_id,
                        company_id=candidate.company_id,
                        relationship_type=candidate.relationship_type,
                        confidence_level=candidate.confidence_level,
                        match_score=candidate.match_score,
                        verification_status=candidate.verification_status,
                        evidence_summary=candidate.evidence_summary,
                        source_urls=candidate.source_urls,
                        is_confirmed=candidate.is_confirmed,
                    )
                    if created:
                        result.links_created += 1
                    else:
                        result.links_updated += 1
                    result.link_ids.append(link.id)

        exec_row = self._logger.log_action(
            session,
            agent_name="relationship_mapping",
            task_description="Executed deterministic recruiter-opportunity relationship mapping",
            execution_status="success",
            output_summary=(
                f"backfilled_opps={result.opportunities_linked_to_companies} "
                f"ambiguous={result.ambiguous_opportunities_skipped} "
                f"pairs={result.pairs_evaluated} created={result.links_created} "
                f"updated={result.links_updated} unchanged={result.links_unchanged} "
                f"excluded={result.excluded_contacts}"
            ),
        )
        result.execution_id = exec_row.id
        return result
