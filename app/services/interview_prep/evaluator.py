"""Transparent 6-criterion mock interview answer evaluator."""

from __future__ import annotations

import re

from app.services.interview_prep.schemas import AnswerEvaluation


def evaluate_interview_answer(
    *,
    question_text: str,
    expected_concepts: list[str],
    user_answer: str,
) -> AnswerEvaluation:
    """Evaluate a text-based mock interview answer across 6 transparent criteria."""
    cleaned = " ".join((user_answer or "").split())
    lowered = cleaned.lower()

    if len(cleaned) < 15:
        return AnswerEvaluation(
            score=0.0,
            criteria_scores={
                "technical_correctness": 0.0,
                "conceptual_understanding": 0.0,
                "explanation_clarity": 0.0,
                "problem_solving_approach": 0.0,
                "completeness": 0.0,
                "relevance": 0.0,
            },
            matched_concepts=[],
            missing_concepts=list(expected_concepts),
            evaluation_status="needs_practice",
            feedback="Answer is too brief to evaluate technical depth. Expand with key concepts and concrete steps.",
        )

    matched: list[str] = []
    missing: list[str] = []
    for concept in expected_concepts:
        c_low = concept.lower()
        if c_low in lowered or all(tok in lowered for tok in c_low.split() if len(tok) > 2):
            matched.append(concept)
        else:
            missing.append(concept)

    concept_ratio = len(matched) / max(1, len(expected_concepts))
    word_count = len(cleaned.split())
    has_structure = bool(re.search(r"\b(first|second|then|because|therefore|trade-?off|complexity|example)\b", lowered))

    technical_correctness = round(100.0 * concept_ratio, 1)
    conceptual_understanding = round(min(100.0, 25.0 + 75.0 * concept_ratio), 1)
    explanation_clarity = round(90.0 if (word_count >= 35 and has_structure) else (72.0 if word_count >= 25 else 50.0), 1)
    problem_solving = round(85.0 if has_structure else 55.0, 1)
    completeness = round(min(100.0, 20.0 + 80.0 * concept_ratio), 1)

    q_words = {w for w in re.findall(r"[a-z]{4,}", question_text.lower())}
    overlap = sum(1 for w in q_words if w in lowered)
    relevance = round(min(100.0, 45.0 + 15.0 * overlap), 1) if q_words else 70.0

    overall = round(
        0.25 * technical_correctness
        + 0.20 * conceptual_understanding
        + 0.15 * explanation_clarity
        + 0.15 * problem_solving
        + 0.15 * completeness
        + 0.10 * relevance,
        2,
    )

    if overall >= 75.0 and len(missing) <= 1:
        status = "concept_demonstrated"
    elif overall >= 50.0:
        status = "answer_evaluated"
    else:
        status = "needs_practice"

    feedback_parts = [f"Covered {len(matched)}/{len(expected_concepts)} expected concept(s)."]
    if missing:
        feedback_parts.append(f"Missing concepts to review: {', '.join(missing)}.")
    if not has_structure:
        feedback_parts.append("Structure your answer with clear steps, trade-offs, or complexity notes.")

    return AnswerEvaluation(
        score=overall,
        criteria_scores={
            "technical_correctness": technical_correctness,
            "conceptual_understanding": conceptual_understanding,
            "explanation_clarity": explanation_clarity,
            "problem_solving_approach": problem_solving,
            "completeness": completeness,
            "relevance": relevance,
        },
        matched_concepts=matched,
        missing_concepts=missing,
        evaluation_status=status,  # type: ignore[arg-type]
        feedback=" ".join(feedback_parts),
    )
