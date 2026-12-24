"""Comprehensive Milestone 7 tests: PDF parsing, versioning, quality/ATS, Skill Gap, M6 reassessment, and migrations."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import create_engine, inspect

from app.config.settings import Settings
from app.database.migrations import ensure_m7_columns
from app.database.models import Opportunity
from app.database.repositories.resume_repo import (
    deactivate_resume_version,
    get_active_resume,
    list_resume_analyses,
    set_active_resume,
    update_resume_extracted_data,
)
from app.database.repositories.skill_repo import list_skills, update_learning_progress
from app.database.session import dispose_engines, init_db, session_scope
from app.services.application_assistant.pipeline import ApplicationAssistantEngine
from app.services.resume_intelligence.pdf_parser import parse_resume_pdf
from app.services.resume_intelligence.pipeline import ResumeIntelligenceEngine
from app.services.skill_gap.analyzer import SkillGapEngine
from app.utils.security import compute_dedup_key


def _make_text_pdf_bytes(pages_lines: list[list[str]]) -> bytes:
    """Create a valid multi-page PDF with real extractable text using pypdf."""
    writer = PdfWriter()
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font_dict)

    for lines in pages_lines:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        ops = ["BT", "/F1 11 Tf", "50 740 Td", "14 TL"]
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({escaped}) Tj T*")
        ops.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(ops).encode("latin-1"))
        stream_ref = writer._add_object(stream)
        page[NameObject("/Contents")] = stream_ref

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _setup_db(tmp_path: Path, name: str) -> str:
    db_path = tmp_path / name
    url = f"sqlite:///{db_path.as_posix()}"
    init_db(database_url=url)
    return url


def test_m7_migration_idempotency(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m7_mig.db")
    engine = create_engine(url)
    try:
        r1 = ensure_m7_columns(engine)
        r2 = ensure_m7_columns(engine)
        r3 = ensure_m7_columns(engine)
        assert r1["added_resume_columns"] == []
        assert r2["added_resume_columns"] == []
        assert r3["added_resume_columns"] == []
        assert r1["added_skill_columns"] == []

        insp = inspect(engine)
        assert insp.has_table("resume_analysis_history")
        res_cols = {c["name"] for c in insp.get_columns("resume_versions")}
        for col in ("is_active", "is_archived", "page_count", "parse_status", "quality_score", "ats_report"):
            assert col in res_cols
    finally:
        engine.dispose()
        dispose_engines()


def test_pdf_parser_valid_multipage_scanned_and_invalid() -> None:
    # 1. Valid 2-page PDF
    pdf_bytes = _make_text_pdf_bytes(
        [
            [
                "Saniya Kumari",
                "saniya@example.test | github.com/saniyakumari2007",
                "Education",
                "B.Tech Computer Science Engineering, VIT-AP University, CGPA 9.0",
                "Skills",
                "Python, Generative AI, Agentic AI, LangGraph, RAG, LLM, SQL",
            ],
            [
                "Projects",
                "Built GENESIS multi-agent scientific discovery and research auditing system with LangGraph and RAG.",
                "Experience",
                "Co-Lead of Generative AI in university club",
            ],
        ]
    )
    parsed = parse_resume_pdf(pdf_bytes)
    assert parsed.parse_status == "parsed"
    assert parsed.page_count == 2
    assert "education" in parsed.sections
    assert "skills" in parsed.sections
    assert "projects" in parsed.sections
    assert "Python" in parsed.extracted_skills
    assert "LangGraph" in parsed.extracted_skills

    # 2. Scanned / empty PDF (blank page)
    blank_writer = PdfWriter()
    blank_writer.add_blank_page(width=612, height=792)
    blank_buf = io.BytesIO()
    blank_writer.write(blank_buf)
    scanned = parse_resume_pdf(blank_buf.getvalue())
    assert scanned.parse_status == "scanned_or_empty"
    assert scanned.page_count == 1

    # 3. Invalid PDF bytes
    bad = parse_resume_pdf(b"not a valid pdf file")
    assert bad.parse_status == "failed"


def test_resume_versioning_comparison_manual_fix_and_m6_reassessment(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m7_res.db")
    cfg = Settings(database_url=url, data_dir=tmp_path / "data")
    try:
        with session_scope(url) as session:
            opp = Opportunity(
                dedup_key=compute_dedup_key("opp", "acme", "rag-intern"),
                company_name="Acme AI",
                position="RAG & Python Intern",
                description="Build RAG and Agentic AI pipelines using Python, LangGraph, and Docker.",
                official_apply_url="https://acme.example.test/apply",
                source_url="https://acme.example.test/apply",
            )
            session.add(opp)
            session.flush()

            res_engine = ResumeIntelligenceEngine(settings=cfg)
            pdf_v1 = _make_text_pdf_bytes(
                [
                    [
                        "Education",
                        "B.Tech CSE VIT-AP University CGPA 9.0",
                        "Skills",
                        "Python, SQL",
                        "Projects",
                        "Built GENESIS auditing assistant in Python.",
                    ]
                ]
            )
            pdf_v2 = _make_text_pdf_bytes(
                [
                    [
                        "saniya@example.test | github.com/saniyakumari2007",
                        "Education",
                        "B.Tech CSE VIT-AP University CGPA 9.0",
                        "Skills",
                        "Python, Generative AI, Agentic AI, LangGraph, RAG, LLM, SQL",
                        "Projects",
                        "Built GENESIS multi-agent scientific discovery system with LangGraph and RAG.",
                    ]
                ]
            )

            v1 = res_engine.upload_and_parse_pdf(session, version_label="v1-base", pdf_bytes=pdf_v1, is_base=True, set_active=True)
            v2 = res_engine.upload_and_parse_pdf(session, version_label="v2-genai", pdf_bytes=pdf_v2, set_active=True)

            assert get_active_resume(session).id == v2.id
            assert v2.quality_score is not None and v2.ats_score is not None
            assert "proprietary" in (v2.ats_report or {}).get("disclaimer", "").lower()

            cmp_res = res_engine.compare_versions(session, v1.id, v2.id)
            assert "LangGraph" in cmp_res.added_skills
            assert cmp_res.quality_delta is not None and cmp_res.quality_delta > 0

            # Manual correction
            update_resume_extracted_data(session, v1.id, extracted_skills=["Python", "SQL", "FastAPI"])
            assert "FastAPI" in v1.extracted_skills

            # M6 prepare with v1, then reassess with v2 -> historical snapshot preserved
            app_res = ApplicationAssistantEngine(settings=cfg).prepare_from_opportunity(
                session, opp.id, resume_version_id=v1.id, is_mock=True
            )
            new_match = res_engine.reassess_application_with_resume(
                session, application_id=app_res.application_id, resume_version_id=v2.id
            )
            assert new_match.match_score > app_res.resume_match.match_score

            hist = list_resume_analyses(session, application_id=app_res.application_id)
            types = {h.analysis_type for h in hist}
            assert "application_match_snapshot" in types
            assert "application_match" in types

            # Deactivate v1 without deleting history
            set_active_resume(session, v2.id)
            deactivate_resume_version(session, v1.id)
            assert v1.is_archived is True
            assert len(list_resume_analyses(session, resume_version_id=v1.id)) >= 1
    finally:
        dispose_engines()


def test_skill_gap_classification_and_demonstrated_evidence_guard(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m7_sg.db")
    cfg = Settings(database_url=url, data_dir=tmp_path / "data")
    try:
        with session_scope(url) as session:
            opp = Opportunity(
                dedup_key=compute_dedup_key("opp", "nova", "ml-intern"),
                company_name="Nova Labs",
                position="GenAI Intern",
                description="Looking for Python, RAG, PyTorch, and Docker experience.",
                official_apply_url="https://nova.example.test/apply",
                source_url="https://nova.example.test/apply",
            )
            session.add(opp)
            session.flush()

            pdf_bytes = _make_text_pdf_bytes(
                [
                    [
                        "Skills",
                        "Python, RAG, PyTorch",
                        "Projects",
                        "Built GENESIS RAG pipeline in Python.",  # PyTorch listed in Skills, NOT in Projects
                    ]
                ]
            )
            ResumeIntelligenceEngine(settings=cfg).upload_and_parse_pdf(
                session, version_label="v1", pdf_bytes=pdf_bytes, set_active=True
            )

            report = SkillGapEngine().run_analysis(session, persist=True)
            by_name = {i.skill_name: i for i in report.items}
            assert by_name["Python"].evidence_status == "demonstrated"
            assert by_name["RAG"].evidence_status == "demonstrated"
            # PyTorch is listed on resume but NOT demonstrated in projects
            assert by_name["PyTorch"].evidence_status == "listed_not_demonstrated"
            assert by_name["Docker"].evidence_status == "missing"

            # Cannot mark Docker demonstrated without evidence notes
            persisted_docker = next(s for s in list_skills(session) if s.name == "Docker")
            with pytest.raises(ValueError, match="without user-provided evidence"):
                update_learning_progress(session, persisted_docker.id, learning_status="demonstrated")

            update_learning_progress(
                session,
                persisted_docker.id,
                learning_status="demonstrated",
                evidence_notes="Containerized CAREER PILOT with Dockerfile and verified health check.",
            )
            assert persisted_docker.evidence_status == "demonstrated"
            assert persisted_docker.user_has_skill is True
    finally:
        dispose_engines()
