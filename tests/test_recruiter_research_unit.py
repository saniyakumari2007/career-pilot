"""Unit tests for Recruiter Research extraction, verification, domain spoofing, and relevance."""

from __future__ import annotations

import json

import httpx
import pytest

from app.services.discovery.schemas import SearchResult
from app.services.discovery.tavily_client import (
    DiscoveryClientError,
    MissingCredentialError,
)
from app.services.recruiter_research.recruiter_extractor import (
    NvidiaRecruiterExtractor,
    heuristic_extract_contacts,
)
from app.services.recruiter_research.role_and_relevance import classify_and_score_recruiter
from app.services.recruiter_research.schemas import ExtractedRecruiterContact
from app.services.recruiter_research.verification import (
    is_exact_or_subdomain,
    verify_recruiter_contact,
)

USER_PROFILE = {
    "primary_interests": ["Generative AI", "Agentic AI", "RAG systems", "Python development"],
}


def test_exact_or_subdomain_blocks_misleading_suffixes() -> None:
    assert is_exact_or_subdomain("sarvam.ai", "sarvam.ai") is True
    assert is_exact_or_subdomain("careers.sarvam.ai", "sarvam.ai") is True
    assert is_exact_or_subdomain("evil-sarvam.ai", "sarvam.ai") is False
    assert is_exact_or_subdomain("sarvam.ai.attacker.example", "sarvam.ai") is False


def test_verification_distinguishes_official_outdated_conflicting_and_restricted_linkedin() -> None:
    # 1. Official company page with current employment signal -> verified
    c_ok = ExtractedRecruiterContact(
        name="Meera Nair",
        role="Technical Recruiter",
        company_name="Sarvam AI",
        public_profile_url="https://sarvam.ai/team/meera",
        source_url="https://sarvam.ai/team",
        evidence_excerpt="Meera Nair currently serves as Technical Recruiter at Sarvam AI.",
        has_current_employment_signal=True,
    )
    v_ok = verify_recruiter_contact(
        contact=c_ok, target_company_name="Sarvam AI", target_company_domain="sarvam.ai"
    )
    assert v_ok.verification_status == "verified"
    assert v_ok.is_official_company_source is True
    assert v_ok.current_employment_confirmed is True

    # 2. Outdated official biography -> NOT verified current employment
    c_old = ExtractedRecruiterContact(
        name="Vikram Sen",
        role="Formerly Technical Recruiter",
        company_name="Sarvam AI",
        source_url="https://sarvam.ai/blog/2023-recap",
        evidence_excerpt="Vikram Sen, formerly at Sarvam AI in 2023.",
        is_outdated_bio=True,
    )
    v_old = verify_recruiter_contact(
        contact=c_old, target_company_name="Sarvam AI", target_company_domain="sarvam.ai"
    )
    assert v_old.is_outdated is True
    assert v_old.current_employment_confirmed is False
    assert v_old.verification_status == "needs_verification"

    # 3. Conflicting company affiliation -> needs_verification
    c_conf = ExtractedRecruiterContact(
        name="Riya Das",
        role="AI Lead",
        company_name="OtherCorp",
        source_url="https://conference.example/speakers",
    )
    v_conf = verify_recruiter_contact(
        contact=c_conf, target_company_name="Sarvam AI", target_company_domain="sarvam.ai"
    )
    assert v_conf.has_conflicting_affiliation is True
    assert v_conf.verification_status == "needs_verification"

    # 4. LinkedIn URL discovered in permitted snippet -> recorded as restricted/uncorroborated, never scraped
    c_li = ExtractedRecruiterContact(
        name="Karan Mehta",
        role="University Hiring Manager",
        company_name="Sarvam AI",
        public_profile_url="https://www.linkedin.com/in/karan-mehta-example",
        source_url="https://techconf.example/panel",
        evidence_excerpt="Karan Mehta, University Hiring Manager at Sarvam AI (linkedin.com/in/karan-mehta-example).",
    )
    v_li = verify_recruiter_contact(
        contact=c_li, target_company_name="Sarvam AI", target_company_domain="sarvam.ai"
    )
    assert v_li.is_restricted_profile_url is True
    assert v_li.has_accessible_profile_url is False
    assert v_li.verification_status == "partially_verified"
    assert any("restricted platform" in n for n in v_li.notes)


def test_nvidia_extractor_blocks_guessed_emails_and_fabricated_urls() -> None:
    hits = [
        SearchResult(
            title="Team — Noida AI Labs",
            url="https://noidaai.in/team",
            content=(
                "Ananya Verma is Technical Recruiter at Noida AI Labs. "
                "Public careers email: careers@noidaai.in. "
                "Profile: https://www.linkedin.com/in/ananya-verma-demo"
            ),
        )
    ]
    llm_json = {
        "contacts": [
            {
                "name": "Ananya Verma",
                "role": "Technical Recruiter",
                "company_name": "Noida AI Labs",
                "department_or_team": "Talent",
                "technical_specialization": ["Generative AI"],
                "public_profile_url": "https://www.linkedin.com/in/ananya-verma-demo",
                "public_email": "careers@noidaai.in",
                "source_url": "https://noidaai.in/team",
                "evidence_excerpt": "Ananya Verma is Technical Recruiter",
                "has_current_employment_signal": True,
                "is_outdated_bio": False,
                "conflicting_company_detected": False,
                "uncertainty_flags": [],
            },
            {
                "name": "Rohan Gupta",
                "role": "Engineering Manager",
                "company_name": "Noida AI Labs",
                "public_profile_url": "https://invented-profile.example/rohan",
                "public_email": "rohan.gupta@noidaai.in",  # NOT in source text!
                "source_url": "https://noidaai.in/team",
                "evidence_excerpt": "Rohan Gupta",
            },
        ]
    }

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(llm_json)}}]})

    extractor = NvidiaRecruiterExtractor(
        "nvapi-secretkey888",
        min_interval_sec=0.0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    contacts = extractor.extract("Noida AI Labs", hits)
    assert len(contacts) == 2

    # Contact 1: verbatim email and snippet-present LinkedIn URL preserved
    assert contacts[0].public_email == "careers@noidaai.in"
    assert contacts[0].public_profile_url == "https://www.linkedin.com/in/ananya-verma-demo"

    # Contact 2: guessed email & fabricated profile URL discarded
    assert contacts[1].public_email == ""
    assert contacts[1].public_profile_url == ""
    assert any("guessed email" in f for f in contacts[1].uncertainty_flags)
    assert any("unverified profile URL" in f for f in contacts[1].uncertainty_flags)


def test_nvidia_extractor_missing_key_redacts_error_and_handles_bad_json() -> None:
    with pytest.raises(MissingCredentialError):
        NvidiaRecruiterExtractor(api_key="").extract("X", [SearchResult(title="X", url="https://x.in")])

    def err_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Bad key nvapi-secret999")

    with pytest.raises(DiscoveryClientError) as exc_info:
        NvidiaRecruiterExtractor(
            "nvapi-secret999",
            min_interval_sec=0.0,
            max_retries=0,
            http_client=httpx.Client(transport=httpx.MockTransport(err_handler)),
        ).extract("X", [SearchResult(title="X", url="https://x.in")])
    assert "nvapi-secret999" not in str(exc_info.value)

    def bad_json(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "NOT JSON"}}]})

    hits = [
        SearchResult(
            title="Team",
            url="https://x.in/team",
            content="Priya Nair - Technical Recruiter for AI Internships.",
        )
    ]
    out = NvidiaRecruiterExtractor(
        "nvapi-ok123456",
        min_interval_sec=0.0,
        http_client=httpx.Client(transport=httpx.MockTransport(bad_json)),
    ).extract("X", hits)
    assert len(out) == 1
    assert out[0].extraction_method == "heuristic_fallback"
    assert heuristic_extract_contacts("X", []) == []


def test_role_classification_and_relevance_scoring() -> None:
    v_verified = verify_recruiter_contact(
        contact=ExtractedRecruiterContact(
            name="A", role="University Internship Coordinator", company_name="X", source_url="https://x.in/team"
        ),
        target_company_name="X",
        target_company_domain="x.in",
    )
    rel_uni = classify_and_score_recruiter(
        contact=ExtractedRecruiterContact(
            name="A",
            role="University Internship Coordinator",
            company_name="X",
            technical_specialization=["Generative AI", "Python"],
            evidence_excerpt="Coordinates B.Tech summer internships.",
        ),
        verification=v_verified,
        profile=USER_PROFILE,
    )
    assert rel_uni.role_category == "university_coordinator"
    assert rel_uni.relevance_score >= 95.0

    # Non-technical sales/seniority role should NOT get high hiring relevance
    rel_sales = classify_and_score_recruiter(
        contact=ExtractedRecruiterContact(name="B", role="VP of Enterprise Sales", company_name="X"),
        verification=v_verified,
        profile=USER_PROFILE,
    )
    assert rel_sales.role_category == "other"
    assert rel_sales.relevance_score == 15.0

    # Missing role/hiring evidence stays conservative
    rel_empty = classify_and_score_recruiter(
        contact=ExtractedRecruiterContact(name="C", role="", company_name="X"),
        verification=v_verified,
        profile=USER_PROFILE,
    )
    assert rel_empty.role_category == "unknown"
    assert rel_empty.relevance_score == 15.0
