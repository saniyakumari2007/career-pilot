"""Evidence-based organization classification for Company Intelligence."""

from __future__ import annotations

import re

from app.services.company_intelligence.schemas import OrganizationCategory
from app.services.discovery.http_utils import extract_domain

_GOV_DOMAINS = (".gov.in", ".nic.in", ".gov")
_RESEARCH_LAB_MARKERS = (".res.in", "drdo", "isro", "csir", "cair", "tifr", "cdac", "research lab", "research centre", "research center")
_UNIVERSITY_DOMAINS = (".ac.in", ".edu.in", ".edu")
_UNIVERSITY_TEXT = re.compile(r"\b(university|indian institute of technology|iit\b|iiit\b|nit\b|iisc\b|institute of technology)\b", re.I)
_PUBLIC_COMPANY_TEXT = re.compile(r"\b(nasdaq|nyse|nse:|bse:|publicly traded|fortune 500|listed company)\b", re.I)
_NONPROFIT_TEXT = re.compile(r"\b(non-?profit|nonprofit|501\(c\)|foundation|ngo|charitable trust)\b", re.I)
_STARTUP_TEXT = re.compile(r"\b(startup|seed[- ]stage|series [abc]|yc\b|y combinator|founded in 202[0-6]|ai startup)\b", re.I)
_PRIVATE_COMPANY_TEXT = re.compile(r"\b(pvt\.?\s*ltd|private limited|inc\.|corp\.|llc|software company|technology company|enterprise)\b", re.I)


def classify_organization(
    *,
    name: str,
    urls: list[str] | None = None,
    text: str = "",
    llm_suggestion: OrganizationCategory | None = None,
) -> tuple[OrganizationCategory, str]:
    """Classify an organization conservatively from domain and text evidence.

    Returns `(category, evidence_reason)`. Never forces a classification when
    evidence is insufficient (`unknown`).
    """
    domains = [extract_domain(u) for u in (urls or []) if u]
    combined_text = f"{name}\n{text}".strip()

    # 1. Strong domain/institutional evidence
    if any(any(m in d for m in _GOV_DOMAINS) for d in domains):
        if any(any(r in d or r in combined_text.lower() for r in _RESEARCH_LAB_MARKERS) for d in domains):
            return "research_lab", "Government research domain/institutional evidence."
        return "government", "Government domain (.gov/.gov.in/.nic.in)."

    if any(any(u in d for u in _UNIVERSITY_DOMAINS) for d in domains) or _UNIVERSITY_TEXT.search(combined_text):
        return "university", "Academic/university domain or institutional match."

    if any(r in combined_text.lower() for r in _RESEARCH_LAB_MARKERS) or any(".res.in" in d for d in domains):
        return "research_lab", "Research laboratory domain or text evidence."

    # 2. Corporate / nonprofit evidence in text
    if _NONPROFIT_TEXT.search(combined_text):
        return "nonprofit", "Non-profit/foundation evidence in source text."

    if _PUBLIC_COMPANY_TEXT.search(combined_text):
        return "public_company", "Publicly traded company evidence in source text."

    if _STARTUP_TEXT.search(combined_text):
        return "startup", "Startup/venture-backed evidence in source text."

    if _PRIVATE_COMPANY_TEXT.search(combined_text):
        return "private_company", "Private company indicator in source text."

    # 3. Accept non-unknown LLM suggestion only if it isn't contradicted and we have some text
    if llm_suggestion and llm_suggestion != "unknown" and len(combined_text) > 40:
        return llm_suggestion, "LLM-extracted category supported by source context (needs verification)."

    return "unknown", "Insufficient evidence to classify organization."
