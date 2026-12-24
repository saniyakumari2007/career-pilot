"""Interview Preparation orchestration pipeline and realistic roadmap builder."""

from __future__ import annotations

from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.database.base import utc_now
from app.database.models import (
    Application,
    Company,
    InterviewQuestion,
    InterviewSession,
    Opportunity,
    PrepRoadmapTask,
    Skill,
)
from app.database.repositories.interview_repo import (
    add_interview_question,
    create_interview_session,
    create_roadmap_task,
    list_session_questions,
)
from app.database.repositories.profile_repo import get_profile
from app.database.repositories.resume_repo import get_active_resume
from app.logging_system.activity_logger import ActivityLogger
from app.services.interview_prep.evaluator import evaluate_interview_answer
from app.services.interview_prep.question_generator import generate_grounded_questions
from app.services.interview_prep.schemas import AnswerEvaluation, QuestionCategory


class InterviewPrepEngine:
    """Coordinates role-grounded interview sessions, evaluations, and realistic prep roadmaps."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        activity_logger: ActivityLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._logger = activity_logger or ActivityLogger()

    def start_mock_session(
        self,
        session: Session,
        *,
        category: QuestionCategory | None = None,
        difficulty: str = "medium",
        target_role: str = "AI/ML & GenAI Intern",
        opportunity_id: str | None = None,
        application_id: str | None = None,
    ) -> tuple[InterviewSession, list[InterviewQuestion]]:
        """Create a persistent mock interview session with grounded questions."""
        profile = get_profile(session)
        resume = get_active_resume(session)
        opp = session.get(Opportunity, opportunity_id) if opportunity_id else None
        comp = session.get(Company, opp.company_id) if (opp and opp.company_id) else None

        ivs = create_interview_session(
            session,
            category=category or "mixed",
            difficulty=difficulty,
            target_role=opp.position if opp else target_role,
            opportunity_id=opportunity_id,
            application_id=application_id,
            resume_version_id=resume.id if resume else None,
        )

        generated = generate_grounded_questions(
            profile=profile,
            resume=resume,
            opportunity=opp,
            company=comp,
            category_filter=category,
            difficulty=difficulty,
        )

        q_rows: list[InterviewQuestion] = []
        for g in generated:
            q_rows.append(
                add_interview_question(
                    session,
                    session_id=ivs.id,
                    opportunity_id=opportunity_id,
                    category=g.category,
                    difficulty=g.difficulty,
                    relevant_skill=g.relevant_skill,
                    question_text=g.question_text,
                    why_it_matters=g.why_it_matters,
                    expected_concepts=g.expected_concepts,
                    suggested_structure=g.suggested_structure,
                    user_project_ref=g.user_project_ref,
                    source_evidence=g.source_evidence,
                )
            )

        self._logger.log_action(
            session,
            agent_name="interview_preparation",
            task_description=f"Started mock interview session ({ivs.category}, {ivs.difficulty})",
            execution_status="success",
            input_reference=ivs.id,
            output_summary=f"questions={len(q_rows)}, target_role={ivs.target_role}",
        )
        return ivs, q_rows

    def submit_and_evaluate_answer(
        self,
        session: Session,
        *,
        question_id: str,
        user_answer: str,
    ) -> AnswerEvaluation:
        """Persist user answer, evaluate transparently, and update session weak topics."""
        q = session.get(InterviewQuestion, question_id)
        if q is None:
            raise ValueError(f"InterviewQuestion '{question_id}' not found.")

        ev = evaluate_interview_answer(
            question_text=q.question_text,
            expected_concepts=list(q.expected_concepts or []),
            user_answer=user_answer,
        )

        q.user_answer = user_answer.strip()
        q.evaluation_status = ev.evaluation_status
        q.evaluation_score = ev.score
        q.missing_concepts = list(ev.missing_concepts)
        q.feedback = ev.feedback
        q.evaluated_at = utc_now()

        ivs = session.get(InterviewSession, q.session_id)
        if ivs is not None:
            all_qs = list_session_questions(session, ivs.id)
            evaluated = [item for item in all_qs if item.evaluation_score is not None]
            if evaluated:
                ivs.overall_score = round(
                    sum(float(item.evaluation_score or 0.0) for item in evaluated) / len(evaluated),
                    2,
                )
                weak = [
                    item.relevant_skill
                    for item in evaluated
                    if float(item.evaluation_score or 0.0) < 70.0
                ]
                ivs.weak_topics = list(dict.fromkeys(weak))
            if len(evaluated) == len(all_qs) and all_qs:
                ivs.status = "completed"
                ivs.completed_at = utc_now()

        session.flush()
        return ev

    def build_personalized_roadmap(
        self,
        session: Session,
        *,
        max_daily_tasks: int = 3,
    ) -> list[PrepRoadmapTask]:
        """Generate a realistic, non-overloading prep roadmap from deadlines, gaps, and weak topics."""
        today = utc_now().astimezone(ZoneInfo(self._settings.app_timezone)).date()
        created: list[PrepRoadmapTask] = []

        # 1. Check approaching application deadlines / interview stages
        apps = list(session.scalars(select(Application)).all())
        for app_row in apps:
            if app_row.status in ("Assessment", "Interview") and len(created) < max_daily_tasks:
                created.append(
                    create_roadmap_task(
                        session,
                        cadence="daily",
                        title=f"Review {app_row.company_name} ({app_row.position}) role questions & GENESIS project deep dive",
                        topic="Role & Project Prep",
                        target_date=today,
                        priority="high",
                        rationale=f"Application is in '{app_row.status}' stage.",
                        opportunity_id=app_row.opportunity_id,
                    )
                )

        # 2. Weak topics from evaluated interview sessions
        sessions = list(session.scalars(select(InterviewSession)).all())
        for ivs in sessions:
            for topic in ivs.weak_topics or []:
                if len(created) >= max_daily_tasks:
                    break
                created.append(
                    create_roadmap_task(
                        session,
                        cadence="daily",
                        title=f"Revise weak interview topic: {topic}",
                        topic=topic,
                        target_date=today + timedelta(days=1),
                        priority="high",
                        rationale=f"Identified as weak (<70%) in mock session {ivs.id}.",
                    )
                )

        # 3. High-priority skill gaps (weekly target)
        gap_skills = list(
            session.scalars(
                select(Skill)
                .where(Skill.evidence_status.in_(("missing", "listed_not_demonstrated")))
                .order_by(Skill.priority_score.desc())
                .limit(2)
            ).all()
        )
        for sk in gap_skills:
            created.append(
                create_roadmap_task(
                    session,
                    cadence="weekly",
                    title=f"Practice {sk.name} exercise & document verifiable output",
                    topic=sk.name,
                    target_date=today + timedelta(days=7),
                    priority=sk.priority,
                    rationale=f"Skill status is '{sk.evidence_status}' with demand_count={sk.demand_count}.",
                )
            )

        if not created:
            created.append(
                create_roadmap_task(
                    session,
                    cadence="daily",
                    title="Solve 1 Java DSA problem & practice 1 RAG/Agentic AI system explanation",
                    topic="DSA & GenAI Fundamentals",
                    target_date=today,
                    priority="medium",
                    rationale="Baseline daily preparation while opportunities are being discovered.",
                )
            )
        return created
