"""Resume Intelligence orchestration pipeline and M6 application reassessment."""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.database.models import Application, Opportunity, ResumeVersion, Skill
from app.database.repositories.application_repo import update_application_fields
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.resume_repo import (
    create_resume_version,
    get_resume_by_id,
    record_resume_analysis,
)
from app.logging_system.activity_logger import ActivityLogger
from app.services.application_assistant.resume_matcher import match_resume_to_opportunity
from app.services.application_assistant.schemas import ResumeMatchResult
from app.services.resume_intelligence.analyzer import (
    analyze_ats_compatibility,
    analyze_resume_quality,
)
from app.services.resume_intelligence.pdf_parser import parse_resume_pdf
from app.services.resume_intelligence.schemas import (
    ATSCompatibilityReport,
    ResumeComparisonResult,
    ResumeQualityReport,
)
from app.utils.upload_guard import validate_pdf_upload


class ResumeIntelligenceEngine:
    """Coordinates PDF resume ingestion, quality/ATS analysis, comparison, and M6 reassessment."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._logger = activity_logger or ActivityLogger()

    def upload_and_parse_pdf(
        self,
        session: Session,
        *,
        version_label: str,
        pdf_bytes: bytes,
        original_filename: str = "resume.pdf",
        set_active: bool = True,
        is_base: bool = False,
        target_opportunity_id: str | None = None,
        save_dir: Path | None = None,
    ) -> ResumeVersion:
        """Persist uploaded PDF safely in gitignored data/resumes/, parse, and analyze it."""
        safe_stem = validate_pdf_upload(
            filename=original_filename,
            data=pdf_bytes,
            max_mb=self._settings.max_upload_mb,
        )
        resumes_dir = save_dir or (self._settings.data_dir / "resumes")
        resumes_dir.mkdir(parents=True, exist_ok=True)
        dest_path = resumes_dir / f"{safe_stem}_{uuid.uuid4().hex[:8]}.pdf"
        dest_path.write_bytes(pdf_bytes)

        parsed = parse_resume_pdf(pdf_bytes)
        row = create_resume_version(
            session,
            version_label=version_label,
            source_file_path=str(dest_path),
            extracted_text=parsed.extracted_text,
            extracted_skills=parsed.extracted_skills,
            extracted_projects=parsed.extracted_projects,
            extracted_certifications=parsed.extracted_certifications,
            extracted_achievements=parsed.extracted_achievements,
            extracted_sections=parsed.sections,
            page_count=parsed.page_count,
            parse_status=parsed.parse_status,
            parse_warnings=parsed.warnings,
            target_opportunity_id=target_opportunity_id,
            is_base=is_base,
            set_active=set_active,
        )

        self.run_analysis(session, row.id)
        self._logger.log_action(
            session,
            agent_name="resume_intelligence",
            task_description=f"Uploaded and parsed resume '{row.version_label}'",
            execution_status="success" if parsed.parse_status == "parsed" else "partial",
            input_reference=row.id,
            output_summary=f"parse_status={parsed.parse_status}, pages={parsed.page_count}, skills={len(parsed.extracted_skills)}",
        )
        return row

    def run_analysis(
        self,
        session: Session,
        resume_id: str,
        *,
        opportunity_id: str | None = None,
    ) -> tuple[ResumeQualityReport, ATSCompatibilityReport]:
        """Run quality and heuristic ATS analysis and append immutable history."""
        row = get_resume_by_id(session, resume_id)
        if row is None:
            raise ValueError(f"ResumeVersion '{resume_id}' not found.")

        profile = get_profile(session)
        opp = session.get(Opportunity, opportunity_id) if opportunity_id else None

        quality = analyze_resume_quality(row, profile=profile)
        ats = analyze_ats_compatibility(row, opportunity=opp, profile=profile)

        row.quality_score = quality.quality_score
        row.quality_report = quality.model_dump(mode="json")
        row.ats_score = ats.heuristic_score
        row.ats_report = ats.model_dump(mode="json")
        row.suggestions = [r.get("advice", "") for r in quality.recommendations] + ats.recommendations

        record_resume_analysis(
            session,
            resume_version_id=row.id,
            analysis_type="quality_and_ats",
            score=quality.quality_score,
            summary=f"Quality {quality.quality_score:.1f}/100 | Heuristic ATS {ats.heuristic_score:.1f}/100",
            details={"quality": row.quality_report, "ats": row.ats_report},
            opportunity_id=opportunity_id,
        )
        session.flush()
        return quality, ats

    def compare_versions(
        self,
        session: Session,
        version_a_id: str,
        version_b_id: str,
    ) -> ResumeComparisonResult:
        """Compare skills and quality scores between two stored resume versions."""
        a = get_resume_by_id(session, version_a_id)
        b = get_resume_by_id(session, version_b_id)
        if a is None or b is None:
            raise ValueError("Both resume versions must exist to compare.")

        skills_a = {s.strip() for s in (a.extracted_skills or []) if s.strip()}
        skills_b = {s.strip() for s in (b.extracted_skills or []) if s.strip()}
        delta = (
            round((b.quality_score or 0.0) - (a.quality_score or 0.0), 2)
            if (a.quality_score is not None and b.quality_score is not None)
            else None
        )
        return ResumeComparisonResult(
            version_a_id=a.id,
            version_a_label=a.version_label,
            version_b_id=b.id,
            version_b_label=b.version_label,
            added_skills=sorted(skills_b - skills_a),
            removed_skills=sorted(skills_a - skills_b),
            shared_skills=sorted(skills_a & skills_b),
            quality_delta=delta,
        )

    def reassess_application_with_resume(
        self,
        session: Session,
        *,
        application_id: str,
        resume_version_id: str,
    ) -> ResumeMatchResult:
        """Reassess an M6 Application against a new ResumeVersion while preserving historical assessments."""
        app_row = session.get(Application, application_id)
        if app_row is None:
            raise ValueError(f"Application '{application_id}' not found.")
        resume = get_resume_by_id(session, resume_version_id)
        if resume is None:
            raise ValueError(f"ResumeVersion '{resume_version_id}' not found.")

        # Preserve previous assessment snapshot in ResumeAnalysisHistory if one existed
        if app_row.resume_version_id and app_row.resume_match_details:
            record_resume_analysis(
                session,
                resume_version_id=app_row.resume_version_id,
                opportunity_id=app_row.opportunity_id,
                application_id=app_row.id,
                analysis_type="application_match_snapshot",
                score=app_row.resume_match_score,
                summary=f"Previous assessment preserved before switching to {resume.version_label}.",
                details=dict(app_row.resume_match_details),
            )

        opp = session.get(Opportunity, app_row.opportunity_id) if app_row.opportunity_id else None
        profile = get_profile(session)
        skills = list(session.scalars(select(Skill)).all())

        new_match = match_resume_to_opportunity(
            opportunity=opp,
            position=app_row.position,
            profile=profile,
            resume_version=resume,
            tracked_skills=skills,
        )

        record_resume_analysis(
            session,
            resume_version_id=resume.id,
            opportunity_id=app_row.opportunity_id,
            application_id=app_row.id,
            analysis_type="application_match",
            score=new_match.match_score,
            summary=f"Reassessed {app_row.company_name} — {app_row.position} with {resume.version_label}: {new_match.match_score:.1f}%",
            details=new_match.model_dump(mode="json"),
        )

        update_application_fields(
            session,
            app_row.id,
            resume_version_id=resume.id,
            resume_match_score=new_match.match_score,
            resume_match_details=new_match.model_dump(mode="json"),
        )
        return new_match
