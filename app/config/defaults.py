"""Default initial user profile seeded into the database on first launch.

These values strictly reflect the user-provided profile specification.
They can be edited anytime via the Settings page in the Streamlit dashboard.
"""

from __future__ import annotations

from typing import Any

DEFAULT_USER_PROFILE: dict[str, Any] = {
    "full_name": "Saniya Kumari",
    "degree": "B.Tech Computer Science Engineering",
    "university": "VIT-AP University",
    "academic_year": "Second year (progressing towards third year)",
    "cgpa": 9.0,
    "cgpa_note": "First-year CGPA",
    "github_url": "https://github.com/saniyakumari2007",
    "linkedin_url": "",
    "email": "",
    "primary_interests": [
        "Generative AI",
        "Agentic AI",
        "Machine Learning",
        "Large Language Models",
        "RAG systems",
        "NLP",
        "Python development",
        "Software engineering",
    ],
    "flagship_project": (
        "GENESIS — a multi-agent scientific discovery and research auditing system."
    ),
    "leadership_roles": [
        "Co-Lead of Generative AI in a university club",
    ],
    "target_window": "May–June 2027",
    "preferred_duration": "Exactly 2 months",
    "location_priorities": [
        "Noida",
        "Delhi NCR",
        "Remote within India",
        "Other Indian locations (high value)",
    ],
    "preferred_opportunity_types": [
        "Paid technical internships",
        "AI/ML internships",
        "Generative AI internships",
        "Agentic AI internships",
        "LLM and RAG internships",
        "NLP internships",
        "Python development",
        "Software engineering",
        "Research internships",
        "Government and institutional research programmes",
        "IIT, IIIT, NIT and reputed research laboratories",
    ],
    "paid_preferred": True,
    "notes": (
        "Never assume eligibility. Always verify academic year, duration, "
        "application dates, stipend, and other requirements."
    ),
}
