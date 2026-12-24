"""Pipeline tests for Milestone 5 LinkedIn Networking discovery, message drafting, and follow-ups."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config.settings import Settings
from app.database.models import Opportunity
from app.database.repositories.activity_repo import set_system_flag
from app.database.repositories.company_repo import create_company
from app.database.repositories.networking_repo import (
    list_networking_records,
    mark_manually_sent,
)
from app.database.repositories.recruiter_repo import list_recruiters
from app.database.session import dispose_engines, init_db, session_scope
from app.services.linkedin_networking.follow_up import prepare_due_follow_ups
from app.services.linkedin_networking.pipeline import (
    generate_and_save_networking_message,
    run_linkedin_discovery_pipeline,
)
from app.services.linkedin_networking.schemas import LinkedInMessageRequest
from app.utils.security import compute_dedup_key


def _setup_db(tmp_path: Path, name: str) -> str:
    db_path = tmp_path / name
    url = f"sqlite:///{db_path.as_posix()}"
    init_db(database_url=url)
    return url


def test_linkedin_discovery_mock_dedup_and_pause(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m5_pipe.db")
    try:
        with session_scope(url) as session:
            comp = create_company(
                session,
                name="Nexus GenAI",
                domain="nexus.example.test",
                ai_ml_activities="LLM and RAG systems",
            )
            opp = Opportunity(
                dedup_key=compute_dedup_key("opp", "nexus", "genai-intern"),
                company_id=comp.id,
                company_name="Nexus GenAI",
                position="GenAI Research Intern",
                official_apply_url="https://nexus.example.test/internships/genai",
                source_url="https://nexus.example.test/internships/genai",
            )
            session.add(opp)
            session.flush()

            res1 = run_linkedin_discovery_pipeline(session, company_id=comp.id, mode="mock")
            assert res1.status == "completed"
            assert res1.contacts_saved == 2
            assert res1.links_created >= 1

            # Second run must not create duplicate recruiters
            res2 = run_linkedin_discovery_pipeline(session, company_id=comp.id, mode="mock")
            assert res2.contacts_saved == 0
            assert len(list_recruiters(session, company_id=comp.id)) == 2

            # System pause blocks discovery
            set_system_flag(session, "system_paused", "true")
            paused_res = run_linkedin_discovery_pipeline(session, company_id=comp.id, mode="mock")
            assert paused_res.status == "paused"
    finally:
        dispose_engines()


def test_generate_message_and_followup_duplicate_prevention(tmp_path: Path) -> None:
    url = _setup_db(tmp_path, "m5_fu.db")
    cfg = Settings(
        database_url=url,
        linkedin_connection_note_max_chars=300,
        linkedin_message_max_chars=1200,
        linkedin_followup_interval_days=7,
    )
    try:
        with session_scope(url) as session:
            comp = create_company(session, name="VectorMind AI", ai_ml_activities="Agentic AI")
            run_linkedin_discovery_pipeline(session, company_id=comp.id, mode="mock", settings=cfg)
            rec = list_recruiters(session, company_id=comp.id)[0]

            record, generated = generate_and_save_networking_message(
                session,
                LinkedInMessageRequest(
                    recruiter_id=rec.id,
                    company_id=comp.id,
                    message_type="recruiter_networking",
                    use_llm=False,
                ),
                settings=cfg,
                mock_mode=True,
            )
            assert record.status == "Ready for Review"
            assert record.is_mock is True
            assert generated.generation_mode == "mock"

            # Mark manually sent 10 days ago so follow-up is due
            mark_manually_sent(
                session,
                record.id,
                sent_at=datetime.now(timezone.utc) - timedelta(days=10),
                followup_interval_days=7,
            )

            fu1 = prepare_due_follow_ups(session, settings=cfg)
            assert fu1.due_count == 1
            assert fu1.created_drafts == 1

            # Running follow-up check again must NOT create duplicate follow-up drafts
            fu2 = prepare_due_follow_ups(session, settings=cfg)
            assert fu2.due_count == 0
            assert fu2.created_drafts == 0

            all_records = list_networking_records(session)
            assert len(all_records) == 2
            assert any(r.message_type == "follow_up" and r.parent_networking_id == record.id for r in all_records)
    finally:
        dispose_engines()
