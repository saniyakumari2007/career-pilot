"""Evidence-backed Career Market Intelligence & Report Generator (Milestone 8)."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    Application,
    Company,
    InterviewSession,
    MarketObservation,
    MarketReport,
    Opportunity,
    Skill,
)
from app.database.repositories.market_repo import (
    create_market_observation,
    list_market_observations,
    save_market_report,
)
from app.logging_system.activity_logger import ActivityLogger
from app.services.market_intelligence.schemas import (
    CareerRecommendation,
    MarketIntelligenceSummary,
)

_SKILL_TERMS: tuple[str, ...] = (
    "Python",
    "Generative AI",
    "Agentic AI",
    "LangGraph",
    "RAG",
    "LLM",
    "NLP",
    "Machine Learning",
    "PyTorch",
    "SQL",
    "Docker",
    "FastAPI",
)

_MIN_SUFFICIENT_SAMPLE = 5


def _infer_role_category(position: str, description: str) -> str:
    blob = f"{position} {description}".lower()
    if any(k in blob for k in ("genai", "generative ai", "llm", "rag", "agentic")):
        return "Generative AI / LLM / RAG"
    if any(k in blob for k in ("research", "scientist", "iit", "iiit", "nit", "lab")):
        return "Research / Academic"
    if any(k in blob for k in ("ml", "machine learning", "nlp", "data science")):
        return "AI / ML / NLP"
    if "python" in blob or "software" in blob:
        return "Python / Software Engineering"
    return "Other Technical"


class MarketIntelligenceEngine:
    """Ingests verified opportunity observations and produces honest weekly/monthly reports."""

    def __init__(self, *, activity_logger: ActivityLogger | None = None) -> None:
        self._logger = activity_logger or ActivityLogger()

    def sync_observations_from_opportunities(self, session: Session) -> int:
        """Record MarketObservation snapshots from persisted Opportunity records without duplicates."""
        opps = list(session.scalars(select(Opportunity)).all())
        existing_urls = {
            obs.source_url for obs in list_market_observations(session, limit=500) if obs.source_url
        }
        added = 0
        for opp in opps:
            src = opp.source_url or opp.official_apply_url
            if src and src in existing_urls:
                continue
            blob = f"{opp.position} {opp.description}".lower()
            skills = [s for s in _SKILL_TERMS if re.search(rf"\b{re.escape(s.lower())}\b", blob)]
            obs_date = opp.discovered_at.date() if opp.discovered_at else utc_now().date()
            create_market_observation(
                session,
                source_type="opportunity_db",
                source_url=src,
                observed_date=obs_date,
                company_name=opp.company_name,
                role_category=_infer_role_category(opp.position, opp.description),
                location=opp.location or "Unspecified",
                duration=opp.duration or "Unspecified",
                stipend_text=opp.stipend or "",
                skills_mentioned=skills,
                confidence="high" if opp.verification_status == "verified" else "medium",
                is_mock=bool(getattr(opp, "is_mock", False) or "example.test" in (src or "")),
            )
            if src:
                existing_urls.add(src)
            added += 1
        return added

    def analyze_market(self, session: Session) -> MarketIntelligenceSummary:
        """Aggregate observed market metrics with explicit sample-size honesty."""
        observations = list_market_observations(session, limit=500)
        n = len(observations)
        sufficient = n >= _MIN_SUFFICIENT_SAMPLE

        if n == 0:
            return MarketIntelligenceSummary(
                sample_size=0,
                is_sufficient_sample=False,
                sample_notice="Insufficient data: 0 market observations recorded. Discover opportunities or sync observations first.",
                confidence="Insufficient",
            )

        skill_counter: Counter[str] = Counter()
        role_counter: Counter[str] = Counter()
        loc_counter: Counter[str] = Counter()
        dur_counter: Counter[str] = Counter()
        research_gov = 0
        stipend_cnt = 0
        urls: list[str] = []

        for obs in observations:
            for sk in obs.skills_mentioned or []:
                skill_counter[sk] += 1
            role_counter[obs.role_category] += 1
            loc_counter[obs.location or "Unspecified"] += 1
            dur_counter[obs.duration or "Unspecified"] += 1
            if "research" in obs.role_category.lower() or any(
                k in obs.company_name.lower() for k in ("iit", "iiit", "nit", "gov", "drdo", "isro")
            ):
                research_gov += 1
            if obs.stipend_text and obs.stipend_text.lower() not in ("", "unknown", "unspecified"):
                stipend_cnt += 1
            if obs.source_url:
                urls.append(obs.source_url)

        notice = (
            f"Observed across {n} stored records (sufficient for directional synthesis)."
            if sufficient
            else f"Insufficient sample ({n} < {_MIN_SUFFICIENT_SAMPLE} observations): figures reflect stored records only, not the broader job market."
        )
        conf = "High" if n >= 15 else ("Medium" if sufficient else "Low")

        return MarketIntelligenceSummary(
            sample_size=n,
            is_sufficient_sample=sufficient,
            sample_notice=notice,
            top_skills=skill_counter.most_common(10),
            role_categories=dict(role_counter),
            locations=dict(loc_counter),
            durations=dict(dur_counter),
            research_and_gov_count=research_gov,
            verified_stipend_count=stipend_cnt,
            source_urls=list(dict.fromkeys(urls))[:20],
            confidence=conf,  # type: ignore[arg-type]
        )

    def generate_recommendations(self, session: Session) -> list[CareerRecommendation]:
        """Generate evidence-backed next steps combining M2-M8 signals."""
        recs: list[CareerRecommendation] = []
        summary = self.analyze_market(session)

        # 1. Market + Skill Gap alignment
        if summary.top_skills:
            top_sk, top_cnt = summary.top_skills[0]
            sk_row = session.scalar(select(Skill).where(Skill.name.ilike(top_sk)))
            if sk_row is None or sk_row.evidence_status != "demonstrated":
                recs.append(
                    CareerRecommendation(
                        title=f"Prioritize verifiable {top_sk} practice",
                        category="skill",
                        priority="high",
                        reasoning=f"{top_sk} appears in {top_cnt} observed opportunity/opportunities and is not yet marked demonstrated.",
                        evidence=[f"Market observations mentioning {top_sk}: {top_cnt}"],
                    )
                )

        # 2. Approaching application deadlines
        apps = list(session.scalars(select(Application)).all())
        today = utc_now().date()
        for app_row in apps:
            if app_row.deadline and app_row.status not in ("Submitted", "Rejected", "Withdrawn", "Expired"):
                days_left = (app_row.deadline - today).days
                if 0 <= days_left <= 7:
                    recs.append(
                        CareerRecommendation(
                            title=f"Finalize {app_row.company_name} — {app_row.position} application",
                            category="application",
                            priority="high",
                            reasoning=f"Verified deadline {app_row.deadline.isoformat()} is in {days_left} day(s).",
                            evidence=[f"Application {app_row.id} status={app_row.status}"],
                        )
                    )

        # 3. Interview weak topics
        sessions = list(session.scalars(select(InterviewSession)).all())
        for ivs in sessions:
            if ivs.weak_topics:
                recs.append(
                    CareerRecommendation(
                        title=f"Revise interview weak topics: {', '.join(ivs.weak_topics[:3])}",
                        category="interview",
                        priority="medium",
                        reasoning=f"Mock interview session {ivs.id} scored below 70% on these topics.",
                        evidence=[f"Session overall_score={ivs.overall_score}"],
                    )
                )

        if not recs:
            recs.append(
                CareerRecommendation(
                    title="Discover opportunities and run Skill Gap Analysis",
                    category="project",
                    priority="medium",
                    reasoning="Insufficient opportunity/interview records to personalize further recommendations.",
                    evidence=[f"Market sample_size={summary.sample_size}"],
                )
            )
        return recs

    def generate_market_report(
        self,
        session: Session,
        *,
        report_type: Literal["weekly", "monthly"] = "weekly",
        period_label: str | None = None,
    ) -> MarketReport:
        """Persist a factual weekly or monthly MarketReport."""
        self.sync_observations_from_opportunities(session)
        summary = self.analyze_market(session)
        recs = self.generate_recommendations(session)

        today = date.today()
        label = period_label or (
            today.strftime("%Y-W%W") if report_type == "weekly" else today.strftime("%Y-%m")
        )

        report = save_market_report(
            session,
            report_type=report_type,
            period_label=label,
            sample_size=summary.sample_size,
            is_sufficient_sample=summary.is_sufficient_sample,
            summary_text=summary.sample_notice,
            metrics=summary.model_dump(mode="json"),
            recommendations=[r.model_dump(mode="json") for r in recs],
        )
        self._logger.log_action(
            session,
            agent_name="career_market_intelligence",
            task_description=f"Generated {report_type} market report ({label})",
            execution_status="success",
            input_reference=report.id,
            output_summary=f"sample_size={summary.sample_size}, sufficient={summary.is_sufficient_sample}",
        )
        return report
