"""Resume Intelligence quality analyzer and transparent heuristic ATS checker."""

from __future__ import annotations

import re

from app.database.models import Opportunity, ResumeVersion, UserProfile
from app.services.application_assistant.resume_matcher import match_resume_to_opportunity
from app.services.resume_intelligence.schemas import (
    ATSCompatibilityReport,
    ResumeQualityReport,
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_ACTION_VERBS_RE = re.compile(
    r"\b(built|designed|implemented|developed|architected|evaluated|automated|trained|integrated|reduced|improved)\b",
    re.I,
)
_TARGET_TERMS: tuple[str, ...] = (
    "generative ai",
    "genai",
    "agentic",
    "llm",
    "rag",
    "nlp",
    "python",
    "machine learning",
)


def analyze_resume_quality(
    resume: ResumeVersion,
    *,
    profile: UserProfile | None = None,
) -> ResumeQualityReport:
    """Evaluate 10 resume quality dimensions grounded in extracted text and sections."""
    text = (resume.extracted_text or "").strip()
    sections = resume.extracted_sections or {}
    lowered = text.lower()

    section_assessments: dict[str, str] = {}
    missing: list[str] = []
    weak: list[str] = []
    recs: list[dict[str, str]] = []
    points = 0.0

    # 1. Education clarity (12 pts)
    if "education" in sections or any(k in lowered for k in ("b.tech", "university", "vit-ap", "cgpa")):
        section_assessments["education"] = "Present"
        points += 12.0
    else:
        section_assessments["education"] = "Missing"
        missing.append("Education section (degree, university, CGPA/year) not clearly detected.")
        recs.append({"area": "Education", "advice": "Include degree, university, expected graduation, and verified CGPA.", "evidence": "No education heading or degree keywords found."})

    # 2. Technical skills (14 pts)
    if len(resume.extracted_skills or []) >= 5:
        section_assessments["skills"] = f"Strong ({len(resume.extracted_skills)} skills extracted)"
        points += 14.0
    elif resume.extracted_skills:
        section_assessments["skills"] = f"Partial ({len(resume.extracted_skills)} skills extracted)"
        points += 8.0
        weak.append("Fewer than 5 technical skills extracted.")
    else:
        section_assessments["skills"] = "Missing"
        missing.append("Technical skills section is missing or empty.")

    # 3. Project descriptions (16 pts)
    if resume.extracted_projects or "projects" in sections:
        proj_blob = sections.get("projects", "\n".join(resume.extracted_projects or []))
        if _ACTION_VERBS_RE.search(proj_blob):
            section_assessments["projects"] = "Clear action-oriented project descriptions"
            points += 16.0
        else:
            section_assessments["projects"] = "Present, lacks strong action verbs"
            points += 10.0
            weak.append("Project bullets lack clear engineering action verbs (e.g., built, designed, evaluated).")
            recs.append({"area": "Projects", "advice": "Start project bullets with concrete action verbs and architecture scope.", "evidence": "Project text lacked action verbs."})
    else:
        section_assessments["projects"] = "Missing"
        missing.append("Projects section not detected.")

    # 4. Relevant experience / leadership (10 pts)
    if "experience" in sections or (profile and profile.leadership_roles and any(r.lower() in lowered for r in profile.leadership_roles)):
        section_assessments["experience"] = "Present"
        points += 10.0
    else:
        section_assessments["experience"] = "Not detected (acceptable for 2nd-year student if projects/leadership are highlighted)"
        points += 4.0

    # 5. Certifications (6 pts)
    if resume.extracted_certifications or "certifications" in sections:
        section_assessments["certifications"] = "Present"
        points += 6.0
    else:
        section_assessments["certifications"] = "Not listed"

    # 6. Technical terminology (10 pts)
    term_hits = [t for t in _TARGET_TERMS if t in lowered]
    if len(term_hits) >= 4:
        section_assessments["technical_terminology"] = f"Strong ({len(term_hits)} target terms)"
        points += 10.0
    elif term_hits:
        section_assessments["technical_terminology"] = f"Moderate ({len(term_hits)} target terms)"
        points += 6.0
    else:
        section_assessments["technical_terminology"] = "Low target terminology"
        weak.append("Limited GenAI/AI/ML/Python terminology detected.")

    # 7. Section completeness (10 pts)
    expected_secs = ("education", "skills", "projects")
    present_cnt = sum(1 for s in expected_secs if s in sections)
    points += round(10.0 * (present_cnt / len(expected_secs)), 2)

    # 8. Formatting & parse consistency (10 pts)
    if resume.parse_status in ("parsed", "manual") and not resume.parse_warnings:
        section_assessments["formatting"] = "Clean text extraction"
        points += 10.0
    elif resume.parse_status in ("parsed", "manual"):
        section_assessments["formatting"] = "Parsed with warnings"
        points += 6.0
    else:
        section_assessments["formatting"] = f"Issue: {resume.parse_status}"
        weak.append(f"Resume parse status is '{resume.parse_status}'.")

    # 9. Achievement descriptions (6 pts)
    if resume.extracted_achievements or "achievements" in sections or re.search(r"\b\d+(?:\.\d+)?\b", text):
        section_assessments["achievements"] = "Present"
        points += 6.0
    else:
        section_assessments["achievements"] = "Limited"

    # 10. Target role alignment (6 pts)
    if any(k in lowered for k in ("ai", "ml", "python", "software", "rag", "llm")):
        section_assessments["target_relevance"] = "Aligned with AI/ML & Python SWE roles"
        points += 6.0
    else:
        section_assessments["target_relevance"] = "Unclear target role focus"

    return ResumeQualityReport(
        quality_score=round(min(100.0, max(0.0, points)), 2),
        section_assessments=section_assessments,
        missing_information=missing,
        weak_descriptions=weak,
        recommendations=recs,
    )


def analyze_ats_compatibility(
    resume: ResumeVersion,
    *,
    opportunity: Opportunity | None = None,
    profile: UserProfile | None = None,
) -> ATSCompatibilityReport:
    """Run transparent heuristic ATS checks (explicitly not a proprietary ATS guarantee)."""
    text = (resume.extracted_text or "").strip()
    sections = resume.extracted_sections or {}
    checks: dict[str, str] = {}
    issues: list[str] = list(resume.parse_warnings or [])
    recs: list[str] = []
    score = 0.0

    # 1. Text extractability (30 pts)
    if resume.parse_status in ("parsed", "manual") and len(text) >= 200:
        checks["text_extraction"] = "Pass (machine-readable text extracted)"
        score += 30.0
    elif len(text) >= 40:
        checks["text_extraction"] = "Partial (short text extracted)"
        score += 15.0
        recs.append("Ensure the PDF uses selectable text rather than embedded images.")
    else:
        checks["text_extraction"] = "Fail (scanned or empty PDF)"
        issues.append("No machine-readable text found; ATS parsers may reject scanned PDFs.")

    # 2. Standard headings (25 pts)
    std_hits = sum(1 for h in ("education", "skills", "projects", "experience") if h in sections)
    checks["standard_headings"] = f"{std_hits}/4 standard headings detected"
    score += round(25.0 * (std_hits / 4.0), 2)
    if std_hits < 3:
        recs.append("Use clear standard headings: Education, Skills, Projects, Experience.")

    # 3. Contact info (15 pts)
    has_email = bool(_EMAIL_RE.search(text))
    has_github = "github.com" in text.lower()
    if has_email and has_github:
        checks["contact_info"] = "Email and GitHub link detected"
        score += 15.0
    elif has_email or has_github:
        checks["contact_info"] = "Partial contact details detected"
        score += 8.0
        recs.append("Include both a professional email and GitHub URL in plain text.")
    else:
        checks["contact_info"] = "Missing email and GitHub link"
        recs.append("Add plain-text email and GitHub link in the resume header.")

    # 4. Unusual formatting indicators (15 pts)
    unusual = len(re.findall(r"[│┃┆▪▫◆❖★☆]", text))
    if unusual == 0:
        checks["formatting_symbols"] = "Clean (no unusual box/glyph characters)"
        score += 15.0
    else:
        checks["formatting_symbols"] = f"Warning ({unusual} decorative glyphs found)"
        score += 7.0
        recs.append("Replace decorative glyphs/tables with standard bullet points.")

    # 5. Readability & length (15 pts)
    words = len(text.split())
    if 150 <= words <= 900:
        checks["readability_length"] = f"Good ({words} words, {resume.page_count or 1} page(s))"
        score += 15.0
    elif words > 0:
        checks["readability_length"] = f"Review length ({words} words)"
        score += 8.0
    else:
        checks["readability_length"] = "Empty"

    kw_pct: float | None = None
    if opportunity is not None:
        match_res = match_resume_to_opportunity(
            opportunity=opportunity,
            profile=profile,
            resume_version=resume,
        )
        total_kw = len(match_res.matched_skills) + len(match_res.missing_skills)
        if total_kw > 0:
            kw_pct = round(100.0 * (len(match_res.matched_skills) / total_kw), 1)
            checks["jd_keyword_coverage"] = f"{kw_pct}% ({len(match_res.matched_skills)}/{total_kw} terms)"

    return ATSCompatibilityReport(
        heuristic_score=round(min(100.0, max(0.0, score)), 2),
        checks=checks,
        parsing_issues=issues,
        keyword_coverage_pct=kw_pct,
        recommendations=recs,
    )
