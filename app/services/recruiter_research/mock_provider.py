"""Explicit mock provider for offline Recruiter Research testing (no paid APIs)."""

from __future__ import annotations

from app.services.discovery.schemas import SearchResult
from app.services.recruiter_research.schemas import ExtractedRecruiterContact


def get_mock_recruiter_search_results(company_name: str) -> list[SearchResult]:
    """Return clearly labeled [MOCK TEST DATA] public team/hiring snippets on example.test."""
    lower = company_name.lower()
    if "drdo" in lower or "cair" in lower:
        return [
            SearchResult(
                title="[MOCK] DRDO CAIR Internship & Training Coordinators",
                url="https://drdo-cair.gov.in.example.test/internships/coordinators",
                content=(
                    "[MOCK TEST DATA] Dr. Kavita Menon serves as University Internship Coordinator "
                    "for B.Tech CSE summer research programmes (public contact: internships@drdo-cair.gov.in.example.test)."
                ),
                source_provider="mock",
                is_mock=True,
            )
        ]
    return [
        SearchResult(
            title=f"[MOCK] {company_name} — Team & Talent Acquisition",
            url="https://noida-genai.example.test/team",
            content=(
                "[MOCK TEST DATA] Ananya Verma is Technical Recruiter leading University & AI/ML Internship hiring. "
                "Arjun Rao is Generative AI Lead for the Multi-Agent RAG team."
            ),
            source_provider="mock",
            is_mock=True,
        )
    ]


def extract_mock_recruiters(
    company_name: str,
    search_results: list[SearchResult],
) -> list[ExtractedRecruiterContact]:
    """Return deterministic mock recruiter contacts with explicit [MOCK TEST DATA] markers."""
    lower = company_name.lower()
    src = search_results[0].url if search_results else ""
    if "drdo" in lower or "cair" in lower:
        return [
            ExtractedRecruiterContact(
                name="Dr. Kavita Menon (MOCK)",
                role="University Internship Coordinator",
                company_name=company_name,
                department_or_team="Student Research & Training",
                technical_specialization=["AI/ML", "Robotics"],
                public_profile_url="https://drdo-cair.gov.in.example.test/internships/coordinators",
                public_email="internships@drdo-cair.gov.in.example.test",
                source_url=src,
                evidence_excerpt="University Internship Coordinator for B.Tech CSE summer research.",
                has_current_employment_signal=True,
                uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
                extraction_method="mock_fixture",
            )
        ]
    return [
        ExtractedRecruiterContact(
            name="Ananya Verma (MOCK)",
            role="Technical Recruiter — University & AI Hiring",
            company_name=company_name,
            department_or_team="Talent Acquisition",
            technical_specialization=["Generative AI", "Python"],
            public_profile_url="https://noida-genai.example.test/team/ananya-verma",
            public_email="",
            source_url=src,
            evidence_excerpt="Technical Recruiter leading University & AI/ML Internship hiring.",
            has_current_employment_signal=True,
            uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
            extraction_method="mock_fixture",
        ),
        ExtractedRecruiterContact(
            name="Arjun Rao (MOCK)",
            role="Generative AI Lead",
            company_name=company_name,
            department_or_team="Applied AI Engineering",
            technical_specialization=["Generative AI", "RAG", "LLMs"],
            public_profile_url="https://noida-genai.example.test/team/arjun-rao",
            public_email="",
            source_url=src,
            evidence_excerpt="Generative AI Lead for the Multi-Agent RAG team.",
            has_current_employment_signal=True,
            uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
            extraction_method="mock_fixture",
        ),
    ]
