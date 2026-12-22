"""Integration tests for EmailOutreachEngine, follow-ups, approvals, and DB persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.config.settings import Settings
from app.database.models import Opportunity
from app.database.repositories.activity_repo import (
    list_agent_executions,
    list_approval_requests,
    set_system_flag,
)
from app.database.repositories.company_repo import create_company
from app.database.repositories.email_repo import (
    get_email_by_id,
    list_email_records,
    list_follow_up_candidates,
    mark_email_sent_with_evidence,
)
from app.database.repositories.recruiter_repo import create_recruiter
from app.database.session import dispose_engines, session_scope
from app.services.email_outreach.follow_up import prepare_follow_up_draft, sync_thread_replies
from app.services.email_outreach.gmail_client import GmailClient
from app.services.email_outreach.gmail_oauth import GmailOAuthManager
from app.services.email_outreach.pipeline import EmailOutreachEngine
from app.utils.security import compute_dedup_key


def _test_settings(tmp_path: Path, db_url: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        data_dir=tmp_path / "data",
        logs_dir=tmp_path / "logs",
        database_url=db_url,
    )


def test_outreach_draft_generation_dedup_approval_and_gmail_save(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    svc = MagicMock()
    svc.users().drafts().create().execute.return_value = {
        "id": "gmail_d_100",
        "message": {"id": "gmail_m_100", "threadId": "gmail_t_100"},
    }
    svc.users().drafts().update().execute.return_value = {
        "id": "gmail_d_100",
        "message": {"id": "gmail_m_101", "threadId": "gmail_t_100"},
    }
    oauth = GmailOAuthManager(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json")
    gmail_client = GmailClient(oauth, min_interval_sec=0.0, max_retries=0, service=svc)
    engine = EmailOutreachEngine(settings=cfg, gmail_client=gmail_client)

    with session_scope(temp_db_url) as session:
        comp = create_company(session, name="Noida GenAI", website_url="https://noidagenai.in", domain="noidagenai.in")
        rec = create_recruiter(
            session,
            name="Ananya Verma",
            role="Technical Recruiter",
            company_name="Noida GenAI",
            company_id=comp.id,
            public_email="ananya@noidagenai.in",
        )
        opp = Opportunity(
            dedup_key=compute_dedup_key("Noida GenAI", "GenAI Intern", "https://noidagenai.in/jobs/1"),
            company_id=comp.id,
            company_name="Noida GenAI",
            position="GenAI Intern",
        )
        session.add(opp)
        session.flush()

        # 1. Generate & save draft to Gmail (creates pending ApprovalRequest, NEVER marks Sent)
        r1 = engine.generate_and_save_draft(
            session,
            email_type="internship_inquiry",
            company_id=comp.id,
            recruiter_id=rec.id,
            opportunity_id=opp.id,
            save_to_gmail=True,
        )
        assert r1.email_record_id is not None
        assert r1.gmail_draft_id == "gmail_d_100"
        assert r1.status == "Draft Saved"
        assert r1.approval_request_id is not None

        # 2. Repeating same outreach prevents duplicate draft
        r2 = engine.generate_and_save_draft(
            session,
            email_type="internship_inquiry",
            company_id=comp.id,
            recruiter_id=rec.id,
            opportunity_id=opp.id,
        )
        assert r2.duplicate_prevented is True
        assert r2.email_record_id == r1.email_record_id

        # 3. Sync update to Gmail draft reuses gmail_d_100
        updated = engine.sync_draft_to_gmail(session, r1.email_record_id, gmail_client)
        assert updated.gmail_message_id == "gmail_m_101"

        # 4. Invalid recipient rejected
        r_bad = engine.generate_and_save_draft(
            session,
            email_type="recruiter_introduction",
            explicit_recipient="not-an-email",
        )
        assert r_bad.errors and r_bad.email_record_id is None

        eml_id = r1.email_record_id

    dispose_engines()
    with session_scope(temp_db_url) as session:
        persisted = get_email_by_id(session, eml_id)
        assert persisted is not None
        assert persisted.status == "Draft Saved"
        assert persisted.approval_status == "pending"
        assert len(list_approval_requests(session, status="pending")) == 1


def test_sent_evidence_follow_up_eligibility_reply_sync_and_dedup(
    temp_db_url: str, tmp_path: Path
) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = EmailOutreachEngine(settings=cfg)
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    with session_scope(temp_db_url) as session:
        comp = create_company(session, name="Lab X", website_url="https://labx.in")
        r = engine.generate_and_save_draft(
            session,
            email_type="research_internship_inquiry",
            company_id=comp.id,
            explicit_recipient="research@labx.in",
        )
        eid = r.email_record_id
        assert eid is not None

        # Cannot mark Sent without verified gmail_message_id
        with pytest.raises(ValueError, match="gmail_message_id"):
            mark_email_sent_with_evidence(session, eid, gmail_message_id="")

        # Mark Sent 10 days ago with verified message ID
        sent_row = mark_email_sent_with_evidence(
            session,
            eid,
            gmail_message_id="msg_verified_1",
            gmail_thread_id="thr_verified_1",
            sent_at=now - timedelta(days=10),
        )
        assert sent_row is not None and sent_row.status == "Sent"
        assert len(list_follow_up_candidates(session, now_utc=now, min_interval_days=7)) == 1

        # Prepare follow-up draft once
        fu1 = prepare_follow_up_draft(session, sent_row, now_utc=now, min_interval_days=7)
        assert fu1 is not None and fu1.parent_email_id == eid

        # Duplicate follow-up prevented
        fu2 = prepare_follow_up_draft(session, sent_row, now_utc=now, min_interval_days=7)
        assert fu2 is None

        # Second sent email that receives a reply -> NOT eligible for follow-up
        r2 = engine.generate_and_save_draft(
            session,
            email_type="internship_inquiry",
            company_id=comp.id,
            explicit_recipient="hr@labx.in",
        )
        assert r2.email_record_id is not None
        sent2 = mark_email_sent_with_evidence(
            session,
            r2.email_record_id,
            gmail_message_id="msg_verified_2",
            gmail_thread_id="thr_verified_2",
            sent_at=now - timedelta(days=10),
        )
        assert sent2 is not None

        svc = MagicMock()
        svc.users().threads().get().execute.return_value = {
            "messages": [
                {
                    "id": "msg_reply_2",
                    "threadId": "thr_verified_2",
                    "labelIds": ["INBOX"],
                    "snippet": "Please share your CV.",
                    "payload": {"headers": [{"name": "From", "value": "hr@labx.in"}]},
                }
            ]
        }
        oauth = GmailOAuthManager(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json")
        g_client = GmailClient(oauth, min_interval_sec=0.0, max_retries=0, service=svc)
        assert sync_thread_replies(session, sent2, g_client) is True
        assert sent2.status == "Replied"
        assert prepare_follow_up_draft(session, sent2, now_utc=now) is None


def test_email_outreach_respects_pause_flag(temp_db_url: str, tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path, temp_db_url)
    engine = EmailOutreachEngine(settings=cfg)
    with session_scope(temp_db_url) as session:
        set_system_flag(session, "system_paused", "true")
        res = engine.generate_and_save_draft(
            session,
            email_type="internship_inquiry",
            explicit_recipient="hr@example.com",
        )
        assert res.paused is True
        assert list_email_records(session) == []
        assert list_agent_executions(session, agent_name="email_outreach")[0].execution_status == "skipped"
