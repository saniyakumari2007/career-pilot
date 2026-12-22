"""Explicit mock provider for offline Company Intelligence testing (no paid APIs)."""

from __future__ import annotations

from app.services.company_intelligence.schemas import ExtractedCompanyInfo
from app.services.discovery.schemas import SearchResult

DEFAULT_MOCK_COMPANIES: tuple[str, ...] = (
    "DRDO CAIR (MOCK)",
    "Noida GenAI Labs (MOCK)",
    "Sample IIT AI Centre (MOCK)",
)


def get_mock_company_search_results(company_name: str) -> list[SearchResult]:
    """Return clearly labeled [MOCK TEST DATA] search hits on example.test domains."""
    lower = company_name.lower()
    if "drdo" in lower or "cair" in lower:
        return [
            SearchResult(
                title="[MOCK] DRDO Centre for Artificial Intelligence & Robotics",
                url="https://drdo-cair.gov.in.example.test/about",
                content=(
                    "[MOCK TEST DATA] Government defence research laboratory working on "
                    "AI/ML, Robotics, NLP, and Autonomous Systems in Bengaluru and Delhi NCR."
                ),
                source_provider="mock",
                is_mock=True,
            ),
            SearchResult(
                title="[MOCK] DRDO Summer Internship & Student Training",
                url="https://drdo-cair.gov.in.example.test/internships",
                content=(
                    "[MOCK TEST DATA] Paid summer research internships for B.Tech CSE undergraduates. "
                    "Applications open for May–June 2027."
                ),
                source_provider="mock",
                is_mock=True,
            ),
        ]
    if "noida" in lower or "genai" in lower:
        return [
            SearchResult(
                title="[MOCK] Noida GenAI Labs — Enterprise RAG & Agentic AI",
                url="https://noida-genai.example.test/",
                content=(
                    "[MOCK TEST DATA] AI startup in Noida, Delhi NCR building multi-agent "
                    "RAG platforms, LLM evaluation tools, and Python SDKs."
                ),
                source_provider="mock",
                is_mock=True,
            ),
            SearchResult(
                title="[MOCK] Careers at Noida GenAI Labs",
                url="https://noida-genai.example.test/careers",
                content=(
                    "[MOCK TEST DATA] Hiring Generative AI and Python engineering interns for 2 months."
                ),
                source_provider="mock",
                is_mock=True,
            ),
        ]
    return [
        SearchResult(
            title=f"[MOCK] {company_name} Overview",
            url="https://sample-iit.ac.in.example.test/research/ai",
            content=(
                "[MOCK TEST DATA] Academic AI research lab conducting NLP and Machine Learning research. "
                "No current internship dates published yet."
            ),
            source_provider="mock",
            is_mock=True,
        )
    ]


def extract_mock_company_info(company_name: str, search_results: list[SearchResult]) -> ExtractedCompanyInfo:
    """Return deterministic structured company info for mock fixtures."""
    lower = company_name.lower()
    urls = [r.url for r in search_results]
    if "drdo" in lower or "cair" in lower:
        return ExtractedCompanyInfo(
            name="DRDO CAIR (MOCK)",
            website_url="https://drdo-cair.gov.in.example.test/about",
            careers_url="https://drdo-cair.gov.in.example.test/internships",
            organization_category="research_lab",
            primary_products="Defence AI, autonomous systems, and decision support platforms.",
            ai_ml_activities="Applied Machine Learning, NLP, and multi-agent autonomy research.",
            research_activities="AI & Robotics R&D for national defence programmes.",
            technical_domains=["AI/ML", "Robotics", "NLP", "Autonomous Systems"],
            relevant_departments=["AI & Computer Vision Division", "Robotics Lab"],
            locations=["Bengaluru", "Delhi NCR"],
            headquarters_location="Bengaluru",
            recruitment_info="Annual student internship & training announcements.",
            hiring_signals=["May–June 2027 student internship notice"],
            internship_availability="confirmed_available",
            internship_information="2-month summer research internship for B.Tech CSE students.",
            source_urls=urls,
            uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
            extraction_method="mock_fixture",
        )
    if "noida" in lower or "genai" in lower:
        return ExtractedCompanyInfo(
            name="Noida GenAI Labs (MOCK)",
            website_url="https://noida-genai.example.test/",
            careers_url="https://noida-genai.example.test/careers",
            organization_category="startup",
            primary_products="Enterprise RAG pipelines and multi-agent workflow orchestration.",
            ai_ml_activities="Generative AI, LLMs, RAG, and Agentic AI evaluation.",
            research_activities="Applied retrieval and agent reliability engineering.",
            technical_domains=["Generative AI", "Agentic AI", "LLMs", "RAG", "Python"],
            relevant_departments=["Applied AI Engineering", "Platform Engineering"],
            locations=["Noida", "Delhi NCR"],
            headquarters_location="Noida",
            recruitment_info="Direct careers page applications.",
            hiring_signals=["Summer GenAI internship listing"],
            internship_availability="confirmed_available",
            internship_information="Paid 2-month internship in Noida.",
            source_urls=urls,
            uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
            extraction_method="mock_fixture",
        )
    return ExtractedCompanyInfo(
        name=company_name,
        website_url="https://sample-iit.ac.in.example.test/research/ai",
        careers_url="",
        organization_category="university",
        primary_products="Academic AI research publications and open-source tools.",
        ai_ml_activities="NLP and Machine Learning research.",
        research_activities="Academic research in foundation models and NLP.",
        technical_domains=["NLP", "Machine Learning"],
        relevant_departments=["Department of Computer Science & Engineering"],
        locations=["India"],
        headquarters_location="",
        recruitment_info="",
        hiring_signals=[],
        internship_availability="no_current_opening_found",
        internship_information="No current internship opening found in mock search results.",
        source_urls=urls,
        uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
        extraction_method="mock_fixture",
    )
