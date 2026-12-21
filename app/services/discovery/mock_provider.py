"""Explicit mock test fixtures for offline testing WITHOUT paid APIs.

Every record uses `example.test` / `ac.in.example.test` placeholder domains and
carries `[MOCK TEST DATA]` labels so synthetic records can NEVER be mistaken
for real live internships.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.services.discovery.schemas import ExtractedOpportunity, SearchResult


def get_mock_search_results(today: date | None = None) -> list[SearchResult]:
    """Return clearly labeled mock search hits covering edge cases."""
    ref = today or date(2026, 12, 21)
    deadline_open = (ref + timedelta(days=25)).isoformat()
    deadline_soon = (ref + timedelta(days=4)).isoformat()
    deadline_past = (ref - timedelta(days=10)).isoformat()

    return [
        SearchResult(
            title="[MOCK] Generative AI & Agentic Systems Intern — Noida AI Labs",
            url="https://careers.noida-ai-labs.example.test/internships/genai-2027?utm_source=test",
            content=(
                "[MOCK TEST DATA] 2-month summer internship (May–June 2027) in Noida (Hybrid). "
                "Work on Python, LangGraph, LLMs, RAG systems, and multi-agent evaluation. "
                "Open to 2nd-year and 3rd-year B.Tech CSE undergraduate students. "
                f"Stipend: INR 30,000/month. Application deadline: {deadline_open}."
            ),
            published_date=ref.isoformat(),
            score=0.95,
            source_provider="mock",
            is_mock=True,
        ),
        SearchResult(
            title="[MOCK] Summer Research Intern (NLP & LLMs) — Delhi Research Centre",
            url="https://delhi-research.example.test/fellowships/summer-2027",
            content=(
                "[MOCK TEST DATA] Paid 8-week research internship in Delhi NCR (May–June 2027). "
                "Skills: Python, PyTorch, NLP, Transformers, RAG. "
                "Eligible: Pre-final and 2nd-year B.Tech students in Computer Science. "
                f"Stipend: INR 20,000/month. Apply by {deadline_soon}."
            ),
            published_date=ref.isoformat(),
            score=0.90,
            source_provider="mock",
            is_mock=True,
        ),
        SearchResult(
            title="[MOCK] AI Research Fellowship — Sample Institute (missing stipend/deadline)",
            url="https://sample-iit.ac.in.example.test/jobs/summer-ai-2027",
            content=(
                "[MOCK TEST DATA] Summer AI/ML internship programme focusing on Machine Learning and Python. "
                "Remote within India. Stipend and application deadline are not published yet. "
                "Students may apply online."
            ),
            published_date=ref.isoformat(),
            score=0.78,
            source_provider="mock",
            is_mock=True,
        ),
        SearchResult(
            title="[MOCK] Graduate ML Engineer Intern — Final Year Only Corp",
            url="https://finalyear-only.example.test/careers/ml-intern",
            content=(
                "[MOCK TEST DATA] Final-year only 6-month internship in Bengaluru. "
                "Must be graduating in 2026 or already graduated. "
                f"Stipend: INR 40,000/month. Deadline: {deadline_open}."
            ),
            published_date=ref.isoformat(),
            score=0.62,
            source_provider="mock",
            is_mock=True,
        ),
        SearchResult(
            title="[MOCK] Past Python Intern — Expired Demo Co",
            url="https://expired-demo.example.test/careers/python-intern",
            content=(
                "[MOCK TEST DATA] Remote India Python internship. "
                f"Applications closed on {deadline_past}."
            ),
            published_date=ref.isoformat(),
            score=0.55,
            source_provider="mock",
            is_mock=True,
        ),
        # Tracking-param duplicate of item 1 to exercise deduplication
        SearchResult(
            title="[MOCK] Generative AI & Agentic Systems Intern — Noida AI Labs",
            url="https://careers.noida-ai-labs.example.test/internships/genai-2027?utm_campaign=dup",
            content="[MOCK TEST DATA] Duplicate tracking URL variant of Noida AI Labs internship.",
            published_date=ref.isoformat(),
            score=0.92,
            source_provider="mock",
            is_mock=True,
        ),
    ]


def extract_mock_opportunity(source: SearchResult, today: date | None = None) -> ExtractedOpportunity:
    """Return deterministic structured extraction for a mock SearchResult."""
    ref = today or date(2026, 12, 21)
    deadline_open = ref + timedelta(days=25)
    deadline_soon = ref + timedelta(days=4)
    deadline_past = ref - timedelta(days=10)
    url = source.url

    if "noida-ai-labs" in url:
        return ExtractedOpportunity(
            is_internship=True,
            company_name="Noida AI Labs (MOCK)",
            position="Generative AI & Agentic Systems Intern",
            description="2-month summer internship building multi-agent RAG and LLM evaluation workflows.",
            official_apply_url=url,
            source_url=url,
            deadline=deadline_open,
            duration="2 months",
            stipend="INR 30,000/month",
            is_paid=True,
            location="Noida",
            work_mode="Hybrid",
            eligibility_text="Open to 2nd-year and 3rd-year B.Tech CSE undergraduate students.",
            required_skills=["Python", "LangGraph", "LLMs", "RAG", "Agentic AI"],
            start_window_hint="May–June 2027",
            uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
            extraction_method="mock_fixture",
        )
    if "delhi-research" in url:
        return ExtractedOpportunity(
            is_internship=True,
            company_name="Delhi Research Centre (MOCK)",
            position="Summer Research Intern (NLP & LLMs)",
            description="8-week research internship in NLP, Transformers, and retrieval-augmented generation.",
            official_apply_url=url,
            source_url=url,
            deadline=deadline_soon,
            duration="8 weeks",
            stipend="INR 20,000/month",
            is_paid=True,
            location="Delhi NCR",
            work_mode="Onsite",
            eligibility_text="Pre-final and 2nd-year B.Tech students in Computer Science.",
            required_skills=["Python", "PyTorch", "NLP", "Transformers", "RAG"],
            start_window_hint="May–June 2027",
            uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
            extraction_method="mock_fixture",
        )
    if "sample-iit" in url:
        return ExtractedOpportunity(
            is_internship=True,
            company_name="Sample Institute (MOCK)",
            position="AI Research Fellowship",
            description="Summer AI/ML internship programme focusing on Machine Learning and Python.",
            official_apply_url=url,
            source_url=url,
            deadline=None,
            duration=None,
            stipend=None,
            is_paid=None,
            location="Remote, India",
            work_mode="Remote",
            eligibility_text="Students may apply online.",
            required_skills=["Python", "Machine Learning"],
            start_window_hint="Summer",
            uncertainty_flags=[
                "[MOCK TEST DATA] Synthetic fixture for offline testing.",
                "Stipend not stated in source.",
                "Deadline not stated in source.",
            ],
            extraction_method="mock_fixture",
        )
    if "finalyear-only" in url:
        return ExtractedOpportunity(
            is_internship=True,
            company_name="Final Year Only Corp (MOCK)",
            position="Graduate ML Engineer Intern",
            description="6-month internship for final-year students graduating in 2026.",
            official_apply_url=url,
            source_url=url,
            deadline=deadline_open,
            duration="6 months",
            stipend="INR 40,000/month",
            is_paid=True,
            location="Bengaluru",
            work_mode="Onsite",
            eligibility_text="Final-year only. Must be graduating in 2026 or already graduated.",
            required_skills=["Python", "Machine Learning"],
            start_window_hint=None,
            uncertainty_flags=["[MOCK TEST DATA] Synthetic fixture for offline testing."],
            extraction_method="mock_fixture",
        )
    return ExtractedOpportunity(
        is_internship=True,
        company_name="Expired Demo Co (MOCK)",
        position="Past Python Intern",
        description="Remote India Python internship whose application window has closed.",
        official_apply_url=url,
        source_url=url,
        deadline=deadline_past,
        duration="2 months",
        stipend=None,
        is_paid=None,
        location="Remote, India",
        work_mode="Remote",
        eligibility_text="",
        required_skills=["Python"],
        start_window_hint=None,
        uncertainty_flags=[
            "[MOCK TEST DATA] Synthetic fixture for offline testing.",
            "Stipend not stated in source.",
        ],
        extraction_method="mock_fixture",
    )
