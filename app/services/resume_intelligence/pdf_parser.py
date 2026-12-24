"""Reliable PDF resume parser using pypdf with multi-page & scanned-PDF detection."""

from __future__ import annotations

import io
import re
from pathlib import Path

from pypdf import PdfReader

from app.services.resume_intelligence.schemas import ParsedResumeResult

_SECTION_HEADERS: dict[str, re.Pattern[str]] = {
    "education": re.compile(r"^(education|academic background|academics)\b[:\s]*$", re.I),
    "skills": re.compile(r"^(technical skills|skills|core competencies|tech stack)\b[:\s]*$", re.I),
    "projects": re.compile(r"^(projects|key projects|academic projects|selected projects)\b[:\s]*$", re.I),
    "experience": re.compile(r"^(experience|work experience|internships|leadership|positions of responsibility)\b[:\s]*$", re.I),
    "certifications": re.compile(r"^(certifications|certificates|licenses|courses)\b[:\s]*$", re.I),
    "achievements": re.compile(r"^(achievements|honors|awards|publications)\b[:\s]*$", re.I),
}

_KNOWN_SKILLS: tuple[str, ...] = (
    "Python",
    "Generative AI",
    "GenAI",
    "Agentic AI",
    "LangGraph",
    "LangChain",
    "LLM",
    "Large Language Models",
    "RAG",
    "NLP",
    "Machine Learning",
    "Deep Learning",
    "PyTorch",
    "TensorFlow",
    "Scikit-Learn",
    "SQL",
    "SQLite",
    "PostgreSQL",
    "FastAPI",
    "Streamlit",
    "Docker",
    "Git",
    "Hugging Face",
    "Transformers",
    "C++",
    "Java",
)


def _split_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current = "header"
    sections[current] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        matched_section: str | None = None
        for sec_name, pat in _SECTION_HEADERS.items():
            if pat.match(line):
                matched_section = sec_name
                break
        if matched_section:
            current = matched_section
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(line)

    return {k: "\n".join(v).strip() for k, v in sections.items() if v}


def _extract_skills(text: str, skills_section: str) -> list[str]:
    found: list[str] = []
    search_blob = f"{skills_section}\n{text}"
    lowered = search_blob.lower()
    for skill in _KNOWN_SKILLS:
        if re.search(rf"\b{re.escape(skill.lower())}\b", lowered):
            found.append(skill)
    if skills_section:
        for token in re.split(r"[,|•;\n]+", skills_section):
            clean = token.strip(" -:\t")
            if 2 <= len(clean) <= 35 and clean.lower() not in {f.lower() for f in found}:
                if not any(ch in clean for ch in (".", ":")):
                    found.append(clean)
    return list(dict.fromkeys(found))


def _extract_bullet_items(section_text: str) -> list[str]:
    if not section_text:
        return []
    items: list[str] = []
    for line in section_text.splitlines():
        clean = line.strip(" •-*–\t")
        if len(clean) >= 6:
            items.append(clean)
    return items[:25]


def parse_resume_pdf(source: bytes | Path) -> ParsedResumeResult:
    """Parse a PDF resume from bytes or file path, detecting invalid and scanned PDFs."""
    warnings: list[str] = []
    try:
        stream = io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else open(source, "rb")
        with stream:
            reader = PdfReader(stream)
            page_count = len(reader.pages)
            page_texts: list[str] = []
            for idx, page in enumerate(reader.pages):
                txt = (page.extract_text() or "").strip()
                if not txt:
                    warnings.append(f"Page {idx + 1} yielded no extractable text.")
                else:
                    page_texts.append(txt)
    except Exception as exc:
        return ParsedResumeResult(
            parse_status="failed",
            page_count=0,
            extracted_text="",
            warnings=[f"PDF parsing failed: {type(exc).__name__}: {exc}"],
        )

    full_text = "\n\n".join(page_texts).strip()
    if page_count == 0 or len(full_text) < 40:
        warnings.append(
            "Extracted text is empty or under 40 characters (likely a scanned/image-only PDF). Please enter or correct text manually."
        )
        return ParsedResumeResult(
            parse_status="scanned_or_empty",
            page_count=page_count,
            extracted_text=full_text,
            warnings=warnings,
        )

    sections = _split_sections(full_text)
    if len(sections) <= 1:
        warnings.append("Standard section headings (Education, Skills, Projects, Experience) were not clearly detected.")

    extracted_skills = _extract_skills(full_text, sections.get("skills", ""))
    extracted_projects = _extract_bullet_items(sections.get("projects", ""))
    extracted_certs = _extract_bullet_items(sections.get("certifications", ""))
    extracted_ach = _extract_bullet_items(sections.get("achievements", ""))

    return ParsedResumeResult(
        parse_status="parsed",
        page_count=page_count,
        extracted_text=full_text,
        sections=sections,
        extracted_skills=extracted_skills,
        extracted_projects=extracted_projects,
        extracted_certifications=extracted_certs,
        extracted_achievements=extracted_ach,
        warnings=warnings,
    )
