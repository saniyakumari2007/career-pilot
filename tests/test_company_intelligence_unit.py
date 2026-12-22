"""Unit tests for Company Intelligence classifier, source verifier, and NVIDIA extractor."""

from __future__ import annotations

import json

import httpx
import pytest

from app.services.company_intelligence.company_classifier import classify_organization
from app.services.company_intelligence.company_extractor import (
    NvidiaCompanyExtractor,
    heuristic_extract_company,
)
from app.services.company_intelligence.source_verifier import verify_company_sources
from app.services.discovery.schemas import SearchResult
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
)


# ---------------------------------------------------------------------------
# Company classifier
# ---------------------------------------------------------------------------
def test_classify_organization_evidence_based() -> None:
    cat_gov, _ = classify_organization(name="MeitY", urls=["https://meity.gov.in/about"])
    assert cat_gov == "government"

    cat_lab, _ = classify_organization(
        name="DRDO CAIR",
        urls=["https://drdo.gov.in/cair"],
        text="Defence research laboratory working on AI & Robotics.",
    )
    assert cat_lab == "research_lab"

    cat_uni, _ = classify_organization(name="IIT Delhi", urls=["https://home.iitd.ac.in"])
    assert cat_uni == "university"

    cat_startup, _ = classify_organization(
        name="Noida GenAI",
        urls=["https://noidagenai.in"],
        text="Seed-stage AI startup founded in 2024 building RAG agents.",
    )
    assert cat_startup == "startup"

    cat_pub, _ = classify_organization(
        name="Infosys",
        text="Publicly traded technology enterprise listed on NSE: INFY and NYSE.",
    )
    assert cat_pub == "public_company"

    cat_np, _ = classify_organization(
        name="AI4Bharat Foundation",
        text="Non-profit research foundation for Indian language models.",
    )
    assert cat_np == "nonprofit"

    cat_unk, _ = classify_organization(name="Mystery Org", urls=[], text="Short note")
    assert cat_unk == "unknown"


# ---------------------------------------------------------------------------
# Source verifier
# ---------------------------------------------------------------------------
def test_source_verifier_handles_verified_institutional_and_conflicting_sources() -> None:
    # 1. Verified official website + careers page
    res_ok = verify_company_sources(
        company_name="Sarvam AI",
        search_results=[
            SearchResult(title="Sarvam AI", url="https://sarvam.ai/"),
            SearchResult(title="Sarvam AI Careers", url="https://sarvam.ai/careers"),
        ],
    )
    assert res_ok.verification_status == "verified"
    assert res_ok.has_official_website is True
    assert res_ok.has_official_careers_page is True
    assert res_ok.conflicting_domains_detected is False

    # 2. Institutional domain is supporting evidence only — NOT automatic full verification if conflicting
    res_conflict = verify_company_sources(
        company_name="Acme Research",
        search_results=[
            SearchResult(title="Acme Careers", url="https://acme.ac.in/careers"),
            SearchResult(title="Acme Official", url="https://acme-ai.com/careers"),
        ],
    )
    assert res_conflict.conflicting_domains_detected is True
    assert res_conflict.verification_status != "verified"

    # 3. Third-party only -> needs_verification & fabricated candidate URLs discarded
    res_3p = verify_company_sources(
        company_name="Beta Corp",
        search_results=[
            SearchResult(title="Beta Corp Reviews", url="https://www.glassdoor.com/Overview/Beta-Corp"),
        ],
        candidate_website_url="https://invented-beta.example",
        candidate_careers_url="https://invented-beta.example/careers",
    )
    assert res_3p.verification_status == "needs_verification"
    assert res_3p.official_website_url == ""
    assert res_3p.official_careers_url == ""
    assert any("Discarded unverified" in n for n in res_3p.notes)

    # 4. Empty search results
    assert verify_company_sources(company_name="Empty", search_results=[]).verification_status == "needs_verification"


# ---------------------------------------------------------------------------
# NVIDIA company extractor
# ---------------------------------------------------------------------------
def test_nvidia_company_extractor_missing_key_raises() -> None:
    extractor = NvidiaCompanyExtractor(api_key=None)
    with pytest.raises(MissingCredentialError):
        extractor.extract("Acme", [SearchResult(title="Acme", url="https://acme.in")])


def test_nvidia_company_extractor_rejects_fabricated_urls_and_redacts_key() -> None:
    hits = [
        SearchResult(
            title="RealLabs AI — Noida",
            url="https://reallabs.in/about",
            content="AI startup in Noida building Agentic AI and RAG systems.",
        ),
        SearchResult(
            title="RealLabs Careers",
            url="https://reallabs.in/careers",
            content="Summer 2027 internships open.",
        ),
    ]
    llm_payload = {
        "name": "RealLabs AI",
        "website_url": "https://reallabs.in/about",
        "careers_url": "https://hallucinated-careers.example/apply",
        "organization_category": "startup",
        "primary_products": "RAG platform",
        "ai_ml_activities": "Agentic AI workflows",
        "research_activities": "Retrieval optimization",
        "technical_domains": ["RAG", "Agentic AI"],
        "relevant_departments": ["Applied AI"],
        "locations": ["Noida"],
        "headquarters_location": "Noida",
        "recruitment_info": "Direct careers page",
        "hiring_signals": ["Summer 2027 internship"],
        "internship_availability": "confirmed_available",
        "internship_information": "Summer 2027 internships open.",
        "source_urls": ["https://reallabs.in/about", "https://invented-source.example/x"],
        "uncertainty_flags": [],
    }

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(llm_payload)}}]})

    extractor = NvidiaCompanyExtractor(
        "nvapi-secretkey999",
        min_interval_sec=0.0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    out = extractor.extract("RealLabs AI", hits)
    assert out.website_url == "https://reallabs.in/about"
    assert out.careers_url == ""  # Fabricated careers URL rejected
    assert "https://invented-source.example/x" not in out.source_urls
    assert any("Discarded unverified careers URL" in f for f in out.uncertainty_flags)
    assert out.internship_availability == "confirmed_available"

    # Error path must redact API key
    def err_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Unauthorized for nvapi-secretkey999")

    bad_extractor = NvidiaCompanyExtractor(
        "nvapi-secretkey999",
        min_interval_sec=0.0,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(err_handler)),
    )
    with pytest.raises(DiscoveryClientError) as exc_info:
        bad_extractor.extract("RealLabs AI", hits)
    assert "nvapi-secretkey999" not in str(exc_info.value)


def test_nvidia_company_extractor_malformed_json_falls_back_conservatively() -> None:
    hits = [
        SearchResult(
            title="Delhi AI Lab",
            url="https://delhiailab.ac.in/research",
            content="Academic lab in New Delhi working on NLP and Machine Learning.",
        )
    ]

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "BROKEN {JSON"}}]})

    extractor = NvidiaCompanyExtractor(
        "nvapi-test123456",
        min_interval_sec=0.0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    out = extractor.extract("Delhi AI Lab", hits)
    assert out.extraction_method == "heuristic_fallback"
    assert out.organization_category == "university"
    assert out.internship_availability == "unknown"  # Absence of internship mention != no internships
    assert any("invalid JSON" in f for f in out.uncertainty_flags)


def test_heuristic_extract_company_never_assumes_no_internships() -> None:
    out = heuristic_extract_company(
        "Quiet Corp",
        [SearchResult(title="Quiet Corp", url="https://quiet.in", content="Python software company in Noida.")],
    )
    assert out.internship_availability == "unknown"
    assert "Noida" in out.locations
