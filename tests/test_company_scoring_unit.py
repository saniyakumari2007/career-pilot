"""Unit and evidence tests for Company Priority Scoring & Verification."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.services.company_scoring.schemas import FACTOR_WEIGHTS
from app.services.company_scoring.scoring_engine import evaluate_company_priority

USER_PROFILE = {
    "academic_year": "Second year (progressing towards third year)",
    "degree": "B.Tech Computer Science Engineering",
    "cgpa": 9.0,
    "primary_interests": [
        "Generative AI",
        "Agentic AI",
        "Large Language Models",
        "RAG systems",
        "NLP",
        "Python development",
    ],
    "target_window": "May–June 2027",
    "preferred_duration": "Exactly 2 months",
    "location_priorities": ["Noida", "Delhi NCR", "Remote within India"],
    "paid_preferred": True,
}


def test_factor_weights_sum_to_100() -> None:
    assert sum(FACTOR_WEIGHTS.values()) == 100.0


def test_verified_strong_company_scores_high_with_high_confidence() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    company = {
        "id": "cmp_1",
        "name": "Noida Agentic Research",
        "domain": "noidaagentic.in",
        "website_url": "https://noidaagentic.in",
        "careers_url": "https://noidaagentic.in/careers",
        "organization_category": "startup",
        "verification_status": "verified",
        "locations": ["Noida", "Delhi NCR"],
        "headquarters_location": "Noida",
        "primary_products": "Multi-agent RAG platform",
        "ai_ml_activities": "Building Generative AI, Agentic AI, LLMs, RAG, NLP, and Python systems.",
        "research_activities": "Published evaluation benchmarks for multi-agent RAG.",
        "technical_domains": ["Generative AI", "Agentic AI", "RAG", "NLP", "Python"],
        "relevant_departments": ["Applied AI Lab", "Platform Engineering"],
        "internship_availability": "confirmed_available",
        "internship_information": "Paid 2-month summer internship for 2nd-year and 3rd-year B.Tech CSE students.",
        "source_urls": ["https://noidaagentic.in", "https://noidaagentic.in/careers"],
        "last_researched_at": now - timedelta(days=2),
    }

    res = evaluate_company_priority(company=company, profile=USER_PROFILE, now_utc=now)
    assert res.company_priority_score >= 90.0
    assert res.company_priority_score == res.normalized_observed_score
    assert res.confidence.evidence_coverage_pct == 100.0
    assert res.confidence.level == "high"
    assert res.confidence.missing_factors == []
    assert "100% factor weight coverage" in res.explanation
    assert "Noida Agentic Research" in res.explanation


def test_missing_information_does_not_penalize_suitability_and_reduces_confidence() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    # Only location, technical domains, and career growth known; internship, academic, stipend, recency missing
    sparse = {
        "id": "cmp_sparse",
        "name": "Sparse AI",
        "domain": "sparse.in",
        "verification_status": "partially_verified",
        "locations": ["Noida"],
        "technical_domains": ["Generative AI", "Python"],
        "ai_ml_activities": "Generative AI and Python engineering team.",
        "internship_availability": "no_current_opening_found",
        "source_urls": ["https://sparse.in"],
    }
    res = evaluate_company_priority(company=sparse, profile=USER_PROFILE, now_utc=now)
    by_key = {f.factor_key: f for f in res.factor_evaluations}
    assert by_key["internship_track_record"].data_status == "missing"
    assert by_key["internship_track_record"].raw_score is None
    assert by_key["academic_alignment"].data_status == "missing"
    assert by_key["compensation_and_paid_potential"].data_status == "missing"
    assert res.confidence.evidence_coverage_pct < 100.0
    assert res.company_priority_score == res.normalized_observed_score
    assert res.confidence.level in ("low", "medium")
    assert "Missing information" in res.explanation
    assert "factor weight coverage" in res.explanation


def test_equal_suitability_different_coverage_yields_equal_priority_and_different_confidence() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    # Company A: 100% coverage, verified, Noida location
    full_co = {
        "id": "cmp_full",
        "name": "Full Evidence Noida",
        "domain": "full.in",
        "website_url": "https://full.in",
        "careers_url": "https://full.in/careers",
        "organization_category": "startup",
        "verification_status": "verified",
        "locations": ["Noida"],
        "ai_ml_activities": "Generative AI, Agentic AI, LLMs, RAG, NLP, Python.",
        "research_activities": "Published RAG benchmarks.",
        "technical_domains": ["Generative AI", "Agentic AI", "RAG", "NLP", "Python"],
        "relevant_departments": ["Applied AI"],
        "internship_availability": "confirmed_available",
        "internship_information": "Paid 2-month summer internship for 2nd-year B.Tech CSE.",
        "source_urls": ["https://full.in", "https://full.in/careers"],
        "last_researched_at": now,
    }
    # Company B: Verified Noida only (15% coverage) -> observed suitability = 100.0, low/insufficient confidence
    noida_only_co = {
        "id": "cmp_loc_only",
        "name": "Noida Location Only",
        "domain": "loconly.in",
        "verification_status": "verified",
        "locations": ["Noida"],
        "source_urls": ["https://loconly.in"],
    }
    # Company C: Verified Noida + confirmed internship (30% coverage) -> lower coverage than full_co
    partial_co = {
        "id": "cmp_partial",
        "name": "Partial Noida Co",
        "domain": "partial.in",
        "verification_status": "verified",
        "locations": ["Noida"],
        "source_urls": ["https://partial.in"],
        "last_researched_at": now,
    }

    res_full = evaluate_company_priority(company=full_co, profile=USER_PROFILE, now_utc=now)
    res_loc = evaluate_company_priority(company=noida_only_co, profile=USER_PROFILE, now_utc=now)
    res_part = evaluate_company_priority(company=partial_co, profile=USER_PROFILE, now_utc=now)

    assert res_loc.company_priority_score == 100.0
    assert res_loc.confidence.evidence_coverage_pct == 15.0
    assert res_loc.confidence.confidence_score < res_part.confidence.confidence_score < res_full.confidence.confidence_score
    assert res_full.confidence.level == "high"
    assert res_loc.confidence.level != "high"


def test_completely_empty_company_returns_zero_and_insufficient_evidence() -> None:
    res = evaluate_company_priority(
        company={"id": "cmp_empty", "name": "Empty Org", "verification_status": "needs_verification"},
        profile=USER_PROFILE,
    )
    assert res.company_priority_score == 0.0
    assert res.confidence.level == "insufficient_evidence"


def test_marketing_ai_buzzword_only_and_confirmed_mismatches() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    company = {
        "id": "cmp_buzz",
        "name": "Buzzword Corp",
        "domain": "buzz.example",
        "verification_status": "verified",
        "primary_products": "Next-gen AI-powered CRM software",
        "locations": ["San Francisco"],
        "internship_availability": "confirmed_available",
        "internship_information": "PhD only unpaid research programme.",
        "source_urls": ["https://buzz.example"],
        "last_researched_at": now,
    }
    res = evaluate_company_priority(company=company, profile=USER_PROFILE, now_utc=now)
    by_key = {f.factor_key: f for f in res.factor_evaluations}
    assert by_key["technical_relevance"].raw_score == 25.0  # Marketing-only cap
    assert by_key["academic_alignment"].data_status == "confirmed_mismatch"
    assert by_key["location_suitability"].data_status == "confirmed_mismatch"
    assert by_key["compensation_and_paid_potential"].data_status == "confirmed_mismatch"
    assert res.company_priority_score == res.normalized_observed_score
    assert res.company_priority_score < 40.0


def test_high_score_can_still_have_low_confidence_when_unverified_and_stale() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    company = {
        "id": "cmp_unv",
        "name": "Unverified GenAI Lab",
        "domain": "unverified-lab.example",
        "verification_status": "unverified",
        "locations": ["Noida"],
        "technical_domains": ["Generative AI", "Agentic AI", "LLM", "RAG", "NLP", "Python"],
        "ai_ml_activities": "Generative AI, Agentic AI, LLMs, RAG, NLP, Python.",
        "research_activities": "LLM research.",
        "source_urls": ["https://random-blog.example/post", "https://other1.example", "https://other2.example"],
        "last_researched_at": now - timedelta(days=45),  # Stale
    }
    res = evaluate_company_priority(company=company, profile=USER_PROFILE, now_utc=now)
    assert res.confidence.has_conflicts is True
    assert res.confidence.freshness_status == "stale"
    assert res.confidence.level in ("low", "insufficient_evidence")


def test_linked_opportunities_summarized_separately_and_excludes_expired() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    company = {
        "id": "cmp_opps",
        "name": "Opps Co",
        "domain": "opps.in",
        "verification_status": "verified",
        "technical_domains": ["Python", "ML"],
        "ai_ml_activities": "Machine learning engineering.",
        "locations": ["Delhi NCR"],
        "source_urls": ["https://opps.in"],
        "last_researched_at": now,
    }
    opps = [
        {"id": "opp_1", "relevance_score": 88.0, "deadline": date(2027, 1, 15), "updated_at": now},
        {"id": "opp_2", "relevance_score": 72.0, "deadline": date(2027, 1, 20), "updated_at": now},
        {"id": "opp_exp", "relevance_score": 95.0, "deadline": date(2026, 12, 1), "updated_at": now},
    ]
    res = evaluate_company_priority(company=company, profile=USER_PROFILE, opportunities=opps, now_utc=now)
    assert res.linked_opportunity_fit.linked_count == 3
    assert res.linked_opportunity_fit.active_count == 2
    assert res.linked_opportunity_fit.best_opportunity_score == 88.0
    assert res.linked_opportunity_fit.average_opportunity_score == 80.0
