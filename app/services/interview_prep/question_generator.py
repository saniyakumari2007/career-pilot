"""Grounded interview question generator across all 9 categories and 12 domains."""

from __future__ import annotations

from app.database.models import Company, Opportunity, ResumeVersion, UserProfile
from app.services.interview_prep.schemas import GeneratedQuestion, QuestionCategory


def generate_grounded_questions(
    *,
    profile: UserProfile | None = None,
    resume: ResumeVersion | None = None,
    opportunity: Opportunity | None = None,
    company: Company | None = None,
    category_filter: QuestionCategory | None = None,
    difficulty: str = "medium",
) -> list[GeneratedQuestion]:
    """Generate role-specific questions grounded strictly in stored user & opportunity data."""
    project_ref = (
        profile.flagship_project
        if profile and profile.flagship_project
        else (resume.extracted_projects[0] if resume and resume.extracted_projects else "")
    )
    resume_skills = list(resume.extracted_skills or []) if resume else []
    primary_skill = resume_skills[0] if resume_skills else "Python"
    opp_pos = opportunity.position if opportunity else "Generative AI / ML Intern"
    opp_comp = company.name if company else (opportunity.company_name if opportunity else "target organization")
    opp_src = (opportunity.official_apply_url or opportunity.source_url) if opportunity else ""

    questions: list[GeneratedQuestion] = [
        GeneratedQuestion(
            category="technical_fundamentals",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="Generative AI & LLMs",
            question_text="Explain how Retrieval-Augmented Generation (RAG) reduces hallucination compared to relying solely on parametric LLM weights, and where retrieval can still fail.",
            why_it_matters="Core conceptual foundation for LLM and RAG internship roles.",
            expected_concepts=["chunking", "embeddings", "vector retrieval", "context window", "faithfulness", "grounding"],
            suggested_structure="1) Define RAG pipeline -> 2) Retrieval vs generation failure modes -> 3) Mitigation (reranking, citations).",
            user_project_ref=project_ref,
        ),
        GeneratedQuestion(
            category="programming_concepts",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="Python & Java",
            question_text="Compare Python's GIL and asyncio concurrency model with Java's multithreading and ExecutorService for I/O-bound LLM API calls vs CPU-bound preprocessing.",
            why_it_matters="Tests backend engineering judgment across Python and Java.",
            expected_concepts=["gil", "asyncio", "i/o-bound", "cpu-bound", "threads", "executorservice"],
            suggested_structure="1) Python GIL behavior -> 2) Async I/O vs multiprocessing -> 3) Java thread pool comparison.",
        ),
        GeneratedQuestion(
            category="dsa_problem_solving",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="Java & DSA",
            question_text="Given a stream of internship application deadlines, how would you use a PriorityQueue (min-heap) in Java to retrieve the next k expiring deadlines efficiently?",
            why_it_matters="Applies classic heap/priority queue DSA to real scheduling problems.",
            expected_concepts=["min-heap", "priorityqueue", "time complexity", "o(n log k)", "comparator"],
            suggested_structure="1) Clarify constraints -> 2) Heap invariant -> 3) Java PriorityQueue code sketch & O(n log k) analysis.",
        ),
        GeneratedQuestion(
            category="project_based",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="Agentic AI & LangGraph",
            question_text=(
                f"Walk through the architecture of {project_ref or 'your multi-agent project'}: "
                "how did you prevent infinite agent loops, validate outputs, and handle partial tool failures?"
            ),
            why_it_matters="Evaluates real engineering ownership of stored project work.",
            expected_concepts=["state management", "bounded retries", "validation", "deterministic fallback", "observability"],
            suggested_structure="1) System goal -> 2) Agent/state flow -> 3) Failure handling & verification.",
            user_project_ref=project_ref,
        ),
        GeneratedQuestion(
            category="resume_based",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill=primary_skill,
            question_text=f"Your resume highlights {primary_skill}. Describe a concrete bug or bottleneck you debugged using {primary_skill} and how you verified the fix.",
            why_it_matters="Verifies depth behind skills listed on the active resume.",
            expected_concepts=["root cause", "debugging", "testing", "verification", "trade-offs"],
            suggested_structure="1) Problem symptom -> 2) Diagnosis -> 3) Fix & regression test.",
            user_project_ref=project_ref,
        ),
        GeneratedQuestion(
            category="job_description_specific",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="SQL & Databases",
            question_text=(
                f"For the {opp_pos} role at {opp_comp}, how would you design a relational schema and deduplication strategy "
                "to avoid duplicate records while preserving historical audit trails?"
            ),
            why_it_matters="Connects database design directly to role requirements.",
            expected_concepts=["unique constraint", "foreign key", "index", "idempotency", "audit table"],
            suggested_structure="1) Schema entities -> 2) Dedup key & constraints -> 3) Transaction safety.",
            source_evidence=opp_src,
        ),
        GeneratedQuestion(
            category="company_and_role_research",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="Company Alignment",
            question_text=(
                f"Based on {opp_comp}'s publicly documented technical focus"
                f"{(' (' + company.ai_ml_activities[:80] + ')') if company and company.ai_ml_activities else ''}, "
                f"what engineering challenges do you expect in the {opp_pos} team?"
            ),
            why_it_matters="Checks genuine, evidence-based preparation for the target organization.",
            expected_concepts=["company domain", "technical stack", "engineering trade-offs", "impact"],
            suggested_structure="1) Reference verified company work -> 2) Connect to relevant skills -> 3) Ask thoughtful question.",
            source_evidence=company.website_url if company else opp_src,
        ),
        GeneratedQuestion(
            category="behavioral",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="Leadership & Collaboration",
            question_text=(
                "Tell me about a time in your university club leadership or team project when requirements were ambiguous "
                "or a teammate's approach differed from yours. How did you resolve it?"
            ),
            why_it_matters="Assesses communication and teamwork using stored leadership context.",
            expected_concepts=["situation", "task", "action", "result", "listening", "trade-offs"],
            suggested_structure="Use STAR (Situation, Task, Action, Result) grounded in actual club/project events.",
            user_project_ref=", ".join(profile.leadership_roles) if profile and profile.leadership_roles else "",
        ),
        GeneratedQuestion(
            category="scenario_based",
            difficulty=difficulty,  # type: ignore[arg-type]
            relevant_skill="NLP & ML Evaluation",
            question_text=(
                "Suppose an LLM extraction pipeline in production starts returning malformed JSON or hallucinated URLs for 15% of inputs. "
                "How do you diagnose and mitigate this safely?"
            ),
            why_it_matters="Tests practical AI engineering resilience and safety.",
            expected_concepts=["schema validation", "pydantic", "provenance check", "fallback", "logging"],
            suggested_structure="1) Detect & isolate -> 2) Strict schema/provenance guard -> 3) Fallback & regression tests.",
        ),
    ]

    if category_filter:
        return [q for q in questions if q.category == category_filter]
    return questions
