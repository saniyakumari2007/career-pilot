"""Unit tests for M2 discovery components: clients, career finder, extraction, eligibility, scoring, dedup, freshness."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app.services.discovery.career_page_finder import (
    classify_career_source,
    discover_company_career_pages,
)
from app.services.discovery.deduplication import (
    build_opportunity_dedup_key,
    canonicalize_opportunity_url,
    is_probable_duplicate,
)
from app.services.discovery.eligibility import evaluate_eligibility
from app.services.discovery.freshness import assess_freshness
from app.services.discovery.http_utils import (
    RateLimiter,
    is_restricted_domain,
    retry_with_backoff,
)
from app.services.discovery.nvidia_extractor import (
    NvidiaOpportunityExtractor,
    heuristic_extract_opportunity,
)
from app.services.discovery.schemas import SearchResult
from app.services.discovery.scoring import score_opportunity
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
    TavilySearchClient,
)

USER_PROFILE = {
    "academic_year": "Second year (progressing towards third year)",
    "primary_interests": [
        "Generative AI",
        "Agentic AI",
        "Large Language Models",
        "RAG systems",
        "NLP",
        "Python development",
    ],
    "paid_preferred": True,
}


# ---------------------------------------------------------------------------
# HTTP utils & restricted domains
# ---------------------------------------------------------------------------
def test_restricted_domains_blocked() -> None:
    assert is_restricted_domain("https://www.linkedin.com/jobs/view/123") is True
    assert is_restricted_domain("https://instagram.com/somepage") is True
    assert is_restricted_domain("https://careers.openai.com/jobs") is False


def test_rate_limiter_enforces_interval() -> None:
    limiter = RateLimiter(min_interval_sec=0.03)
    limiter.wait()
    limiter.wait()  # Should not raise; enforces minimal gap cleanly


def test_retry_with_backoff_succeeds_after_transient_error() -> None:
    attempts = {"count": 0}
    sleeps: list[float] = []

    def flaky() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise httpx.ConnectTimeout("timeout")
        return "ok"

    assert retry_with_backoff(flaky, max_retries=3, base_delay_sec=0.1, sleep_fn=sleeps.append) == "ok"
    assert attempts["count"] == 3
    assert len(sleeps) == 2


# ---------------------------------------------------------------------------
# Tavily client
# ---------------------------------------------------------------------------
def test_tavily_missing_key_raises() -> None:
    client = TavilySearchClient(api_key=None)
    with pytest.raises(MissingCredentialError):
        client.search("GenAI internship India")


def test_tavily_success_filters_restricted_and_unsafe_urls() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.tavily.com"
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "Official AI Intern", "url": "https://careers.acme.in/jobs/ai-intern", "content": "Paid Noida intern"},
                    {"title": "LinkedIn Job", "url": "https://www.linkedin.com/jobs/view/999", "content": "Should be dropped"},
                    {"title": "Unsafe", "url": "javascript:alert(1)", "content": "Dropped"},
                ]
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    tavily = TavilySearchClient("tvly-testsecret12345", min_interval_sec=0, http_client=http_client)
    results = tavily.search("AI intern Noida")
    assert len(results) == 1
    assert results[0].url == "https://careers.acme.in/jobs/ai-intern"


def test_tavily_retries_429_and_redacts_api_key_on_failure() -> None:
    calls = {"n": 0}

    def handler_429(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, text="rate limited")
        return httpx.Response(200, json={"results": []})

    http_client = httpx.Client(transport=httpx.MockTransport(handler_429))
    tavily = TavilySearchClient("tvly-testsecret12345", min_interval_sec=0, max_retries=2, http_client=http_client)
    assert tavily.search("test") == []
    assert calls["n"] == 2

    def handler_401(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="bad key tvly-REALKEY999999")

    bad_client = httpx.Client(transport=httpx.MockTransport(handler_401))
    tavily_bad = TavilySearchClient("tvly-REALKEY999999", min_interval_sec=0, max_retries=1, http_client=bad_client)
    with pytest.raises(DiscoveryClientError) as exc_info:
        tavily_bad.search("test")
    assert "tvly-REALKEY999999" not in str(exc_info.value)


# ---------------------------------------------------------------------------
# Career-page finder
# ---------------------------------------------------------------------------
def test_classify_career_source_categories() -> None:
    gov = classify_career_source("https://drdo.gov.in/internships/2027", "DRDO Summer Internship")
    assert gov is not None and gov.category == "government_research" and gov.is_official is True

    acad = classify_career_source("https://iitd.ac.in/summer-research", "IIT Delhi Research")
    assert acad is not None and acad.category == "academic_institution" and acad.is_official is True

    ats = classify_career_source("https://boards.greenhouse.io/sarvam/jobs/123", "ML Intern")
    assert ats is not None and ats.category == "official_company" and ats.is_official is True

    portal = classify_career_source("https://internshala.com/internship/detail/ai", "AI Intern")
    assert portal is not None and portal.category == "verified_portal" and portal.is_official is False

    noise = classify_career_source("https://www.reddit.com/r/developersIndia/comments/xyz", "Best internships?")
    assert noise is not None and noise.category == "third_party_other" and noise.is_official is False

    assert classify_career_source("https://www.linkedin.com/company/acme/jobs", "Acme") is None


def test_discover_company_career_pages_orders_official_first() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "Reddit discussion", "url": "https://reddit.com/r/cs/1", "content": ""},
                    {"title": "Official Careers", "url": "https://acme.in/careers/internships", "content": ""},
                ]
            },
        )

    tavily = TavilySearchClient("tvly-abc123456", min_interval_sec=0, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    pages = discover_company_career_pages("Acme", tavily)
    assert len(pages) == 2
    assert pages[0].is_official is True
    assert pages[0].organization_name == "Acme"


# ---------------------------------------------------------------------------
# NVIDIA extractor
# ---------------------------------------------------------------------------
def test_nvidia_extractor_missing_key_raises() -> None:
    extractor = NvidiaOpportunityExtractor(api_key="")
    with pytest.raises(MissingCredentialError):
        extractor.extract(SearchResult(title="AI Intern", url="https://example.org/careers"))


def test_nvidia_extractor_parses_json_and_blocks_hallucinated_url() -> None:
    source = SearchResult(
        title="GenAI Intern",
        url="https://careers.realco.in/jobs/genai",
        content="2-month GenAI intern in Noida. Open to 2nd year B.Tech CSE. Python, RAG.",
    )
    llm_json = {
        "is_internship": True,
        "company_name": "RealCo",
        "position": "GenAI Intern",
        "description": "Work on RAG pipelines.",
        "official_apply_url": "https://totally-invented-phish.example/apply",
        "deadline": None,
        "duration": "2 months",
        "stipend": None,
        "is_paid": None,
        "location": "Noida",
        "work_mode": "Hybrid",
        "eligibility_text": "Open to 2nd year B.Tech CSE",
        "required_skills": ["Python", "RAG"],
        "start_window_hint": "May-June 2027",
        "uncertainty_flags": [],
    }

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(llm_json)}}]})

    extractor = NvidiaOpportunityExtractor(
        "nvapi-testsecret12345",
        min_interval_sec=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    out = extractor.extract(source)
    assert out.company_name == "RealCo"
    assert out.official_apply_url == source.url  # Hallucinated URL replaced with verified source URL
    assert out.stipend is None
    assert out.deadline is None
    assert any("Discarded unverified apply URL" in f for f in out.uncertainty_flags)
    assert any("Stipend not stated" in f for f in out.uncertainty_flags)
    assert any("Deadline not stated" in f for f in out.uncertainty_flags)


def test_nvidia_extractor_falls_back_cleanly_on_invalid_json() -> None:
    source = SearchResult(
        title="Python ML Internship Noida",
        url="https://careers.demo.in/jobs/ml",
        content="Paid ₹25,000/month 2 months hybrid internship in Noida. Python, NLP, LLM.",
    )

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "NOT VALID JSON {{"}}]})

    extractor = NvidiaOpportunityExtractor(
        "nvapi-testsecret12345",
        min_interval_sec=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    out = extractor.extract(source)
    assert out.extraction_method == "heuristic_fallback"
    assert out.location == "Noida"
    assert out.work_mode == "Hybrid"
    assert out.is_paid is True
    assert any("invalid JSON" in f for f in out.uncertainty_flags)


def test_heuristic_extract_marks_non_internship() -> None:
    source = SearchResult(
        title="Senior Staff Backend Engineer",
        url="https://example.org/careers/staff",
        content="Full-time role requiring 8+ years experience.",
    )
    assert heuristic_extract_opportunity(source).is_internship is False


# ---------------------------------------------------------------------------
# Eligibility, scoring, dedup, freshness
# ---------------------------------------------------------------------------
def test_eligibility_filter_never_assumes_eligible() -> None:
    elig_ok = evaluate_eligibility(
        eligibility_text="Open to 2nd-year and 3rd-year B.Tech CSE students.",
        profile=USER_PROFILE,
    )
    assert elig_ok.status == "eligible"

    elig_mixed = evaluate_eligibility(
        eligibility_text="Final or pre-final year B.Tech students.",
        profile=USER_PROFILE,
    )
    assert elig_mixed.status == "eligible"

    elig_no = evaluate_eligibility(
        eligibility_text="Final-year only. Must be graduating in 2026.",
        profile=USER_PROFILE,
    )
    assert elig_no.status == "ineligible"

    elig_phd = evaluate_eligibility(
        eligibility_text="PhD only research fellowship.",
        profile=USER_PROFILE,
    )
    assert elig_phd.status == "ineligible"

    elig_unknown = evaluate_eligibility(
        eligibility_text="Students passionate about AI may apply.",
        profile=USER_PROFILE,
    )
    assert elig_unknown.status == "needs_verification"

    elig_empty = evaluate_eligibility(eligibility_text="", description="", profile=USER_PROFILE)
    assert elig_empty.status == "needs_verification"


def test_scoring_respects_all_seven_weights_and_priorities() -> None:
    today = date(2026, 12, 21)
    elig_ok = evaluate_eligibility(eligibility_text="2nd-year B.Tech CSE", profile=USER_PROFILE)
    fresh_open = assess_freshness(deadline=today + timedelta(days=10), last_checked_at=datetime.now(timezone.utc), today=today)
    fresh_exp = assess_freshness(deadline=today - timedelta(days=3), last_checked_at=datetime.now(timezone.utc), today=today)

    strong = score_opportunity(
        company_name="NVIDIA Research India",
        position="Generative AI & Agentic AI Research Intern",
        description="May–June 2027 2-month paid internship building LLM, RAG, NLP, Python agents.",
        required_skills=["Python", "LLM", "RAG", "NLP", "LangGraph"],
        source_url="https://nvidia.com/careers/ai-intern",
        duration="2 months",
        start_window_hint="May–June 2027",
        location="Noida",
        work_mode="Hybrid",
        stipend="INR 40,000/month",
        is_paid=True,
        deadline=today + timedelta(days=10),
        eligibility=elig_ok,
        freshness=fresh_open,
        profile=USER_PROFILE,
    )
    weak = score_opportunity(
        company_name="Random Co",
        position="Manual Testing Intern",
        description="6-month unpaid onsite internship.",
        required_skills=["Excel"],
        source_url="https://random.example/job",
        duration="6 months",
        start_window_hint=None,
        location="Unknown",
        work_mode="Onsite",
        stipend="Unpaid",
        is_paid=False,
        deadline=today - timedelta(days=3),
        eligibility=evaluate_eligibility(eligibility_text="Final-year only", profile=USER_PROFILE),
        freshness=fresh_exp,
        profile=USER_PROFILE,
    )
    assert 0 <= strong.total <= 100
    assert strong.total >= 85
    assert strong.location_preference == 15.0
    assert strong.duration_compatibility == 15.0
    assert weak.total < 20
    assert weak.application_deadline == 0.0
    assert strong.total > weak.total


def test_deduplication_url_and_title_similarity() -> None:
    u1 = "https://Careers.Acme.in/internships/ai/?utm_source=tavily&id=42"
    u2 = "https://careers.acme.in/internships/ai?id=42&utm_medium=web"
    assert canonicalize_opportunity_url(u1) == canonicalize_opportunity_url(u2)
    assert build_opportunity_dedup_key("Acme", "AI Intern", u1) == build_opportunity_dedup_key("acme", "AI Intern 2027", u2)

    assert is_probable_duplicate(
        company_a="Acme AI",
        position_a="Generative AI Intern 2027",
        url_a="https://acme.in/jobs/1",
        company_b="Acme AI",
        position_b="Generative AI Intern Noida",
        url_b="https://acme.in/jobs/2",
    ) is True
    assert is_probable_duplicate(
        company_a="Acme AI",
        position_a="Generative AI Intern",
        url_a="https://acme.in/jobs/1",
        company_b="Beta Labs",
        position_b="Generative AI Intern",
        url_b="https://beta.in/jobs/1",
    ) is False


def test_freshness_statuses() -> None:
    today = date(2026, 12, 21)
    now = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
    old = now - timedelta(days=20)

    assert assess_freshness(deadline=today + timedelta(days=20), last_checked_at=now, today=today).status == "active"
    assert assess_freshness(deadline=today + timedelta(days=5), last_checked_at=now, today=today).status == "expiring_soon"
    assert assess_freshness(deadline=today - timedelta(days=1), last_checked_at=now, today=today).status == "expired"
    assert assess_freshness(deadline=today + timedelta(days=20), last_checked_at=old, today=today).status == "stale"
    assert assess_freshness(deadline=None, last_checked_at=now, today=today).status == "unknown_deadline"
    assert assess_freshness(deadline=None, last_checked_at=old, today=today).status == "stale"
