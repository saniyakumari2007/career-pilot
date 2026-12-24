"""Explicit mock fixtures for Milestone 5 LinkedIn Networking tests (zero live scraping)."""

from __future__ import annotations

from typing import Any


def get_mock_linkedin_search_results(company_name: str, company_domain: str = "example.test") -> list[dict[str, Any]]:
    """Return synthetic public search snippets on .example.test domains for mock testing."""
    slug = company_name.lower().replace(" ", "-")
    return [
        {
            "title": f"Priya Sharma - University & AI Talent Recruiter at {company_name}",
            "url": f"https://{company_domain}/team/priya-sharma",
            "content": (
                f"Priya Sharma is a University and Technical Recruiter at {company_name}, "
                "coordinating AI/ML and Generative AI student internships."
            ),
            "published_date": "2026-10-01",
        },
        {
            "title": f"Rohan Mehta - Applied AI Engineering Lead | {company_name}",
            "url": f"https://www.linkedin.com/in/rohan-mehta-{slug}-mock",
            "content": (
                f"Rohan Mehta leads LLM and RAG engineering teams at {company_name} in Noida."
            ),
            "published_date": "2026-09-15",
        },
    ]
