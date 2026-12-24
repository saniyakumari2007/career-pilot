"""Repository for InterviewSession, InterviewQuestion, DSAPracticeRecord, and PrepRoadmapTask."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.models import (
    DSAPracticeRecord,
    InterviewQuestion,
    InterviewSession,
    PrepRoadmapTask,
)


def create_interview_session(
    session: Session,
    *,
    category: str = "mixed",
    difficulty: str = "medium",
    target_role: str = "AI/ML & GenAI Intern",
    opportunity_id: str | None = None,
    application_id: str | None = None,
    resume_version_id: str | None = None,
    notes: str = "",
) -> InterviewSession:
    row = InterviewSession(
        category=category,
        difficulty=difficulty,
        target_role=target_role,
        opportunity_id=opportunity_id,
        application_id=application_id,
        resume_version_id=resume_version_id,
        status="in_progress",
        notes=notes,
    )
    session.add(row)
    session.flush()
    return row


def add_interview_question(
    session: Session,
    *,
    session_id: str,
    category: str,
    difficulty: str,
    relevant_skill: str,
    question_text: str,
    why_it_matters: str = "",
    expected_concepts: list[str] | None = None,
    suggested_structure: str = "",
    user_project_ref: str = "",
    source_evidence: str = "",
    opportunity_id: str | None = None,
) -> InterviewQuestion:
    q = InterviewQuestion(
        session_id=session_id,
        opportunity_id=opportunity_id,
        category=category,
        difficulty=difficulty,
        relevant_skill=relevant_skill,
        question_text=question_text,
        why_it_matters=why_it_matters,
        expected_concepts=list(expected_concepts or []),
        suggested_structure=suggested_structure,
        user_project_ref=user_project_ref,
        source_evidence=source_evidence,
    )
    session.add(q)
    session.flush()
    return q


def list_interview_sessions(session: Session, *, limit: int = 100) -> list[InterviewSession]:
    stmt = select(InterviewSession).order_by(desc(InterviewSession.created_at)).limit(limit)
    return list(session.scalars(stmt).all())


def list_session_questions(session: Session, session_id: str) -> list[InterviewQuestion]:
    stmt = (
        select(InterviewQuestion)
        .where(InterviewQuestion.session_id == session_id)
        .order_by(InterviewQuestion.created_at.asc())
    )
    return list(session.scalars(stmt).all())


def upsert_dsa_problem(
    session: Session,
    *,
    topic: str,
    problem_title: str,
    language: str = "Java",
    difficulty: str = "Medium",
    problem_statement: str = "",
    constraints_text: str = "",
    hints: list[str] | None = None,
    expected_approach: str = "",
    time_complexity: str = "",
    space_complexity: str = "",
    test_cases: list[str] | None = None,
) -> DSAPracticeRecord:
    existing = session.scalar(
        select(DSAPracticeRecord).where(
            DSAPracticeRecord.topic == topic,
            DSAPracticeRecord.problem_title == problem_title,
        )
    )
    if existing is not None:
        return existing

    row = DSAPracticeRecord(
        topic=topic,
        problem_title=problem_title,
        language=language,
        difficulty=difficulty,
        problem_statement=problem_statement,
        constraints_text=constraints_text,
        hints=list(hints or []),
        expected_approach=expected_approach,
        time_complexity=time_complexity,
        space_complexity=space_complexity,
        test_cases=list(test_cases or []),
        status="not_started",
    )
    session.add(row)
    session.flush()
    return row


def list_dsa_problems(
    session: Session,
    *,
    topic: str | None = None,
    limit: int = 200,
) -> list[DSAPracticeRecord]:
    stmt = select(DSAPracticeRecord).order_by(DSAPracticeRecord.topic.asc(), DSAPracticeRecord.problem_title.asc())
    if topic:
        stmt = stmt.where(DSAPracticeRecord.topic == topic)
    return list(session.scalars(stmt.limit(limit)).all())


def update_dsa_practice_status(
    session: Session,
    problem_id: str,
    *,
    status: str,
    user_solution_notes: str = "",
) -> DSAPracticeRecord:
    """Update DSA practice status; prevents marking 'completed' without solution notes."""
    if status not in ("not_started", "attempted", "completed"):
        raise ValueError(f"Invalid DSA status '{status}'.")
    row = session.get(DSAPracticeRecord, problem_id)
    if row is None:
        raise ValueError(f"DSAPracticeRecord '{problem_id}' not found.")
    if status == "completed" and not (user_solution_notes.strip() or row.user_solution_notes.strip()):
        raise ValueError("Cannot mark a DSA problem as 'completed' without solution notes or practice work.")
    row.status = status
    if user_solution_notes.strip():
        row.user_solution_notes = user_solution_notes.strip()
    row.last_practiced_at = utc_now()
    session.flush()
    return row


def create_roadmap_task(
    session: Session,
    *,
    cadence: str,
    title: str,
    topic: str,
    target_date: date | None = None,
    priority: str = "medium",
    rationale: str = "",
    opportunity_id: str | None = None,
) -> PrepRoadmapTask:
    row = PrepRoadmapTask(
        opportunity_id=opportunity_id,
        cadence=cadence,
        title=title,
        topic=topic,
        target_date=target_date,
        priority=priority,
        status="pending",
        rationale=rationale,
    )
    session.add(row)
    session.flush()
    return row


def list_roadmap_tasks(session: Session, *, status: str | None = None, limit: int = 100) -> list[PrepRoadmapTask]:
    stmt = select(PrepRoadmapTask).order_by(PrepRoadmapTask.target_date.asc(), PrepRoadmapTask.created_at.desc())
    if status:
        stmt = stmt.where(PrepRoadmapTask.status == status)
    return list(session.scalars(stmt.limit(limit)).all())


def update_roadmap_task_status(session: Session, task_id: str, status: str) -> PrepRoadmapTask:
    if status not in ("pending", "completed", "skipped"):
        raise ValueError(f"Invalid task status '{status}'.")
    row = session.get(PrepRoadmapTask, task_id)
    if row is None:
        raise ValueError(f"PrepRoadmapTask '{task_id}' not found.")
    row.status = status
    row.completed_at = utc_now() if status == "completed" else None
    session.flush()
    return row
