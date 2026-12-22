"""Unit tests for Gmail OAuth, GmailClient (mocked), and EmailGenerator."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from google.auth.exceptions import RefreshError

from app.services.email_outreach.email_generator import (
    NvidiaEmailGenerator,
    generate_template_email,
)
from app.services.email_outreach.gmail_client import GmailClient, GmailClientError
from app.services.email_outreach.gmail_oauth import (
    GMAIL_MIN_SCOPES,
    GmailAuthError,
    GmailOAuthManager,
)

USER_PROFILE = {
    "full_name": "Saniya Kumari",
    "degree": "B.Tech Computer Science Engineering",
    "university": "VIT-AP University",
    "academic_year": "Second year",
    "cgpa": 9.0,
    "primary_interests": ["Generative AI", "Agentic AI", "RAG systems", "Python development"],
    "flagship_project": "GENESIS — a multi-agent scientific discovery and research auditing system.",
    "leadership_roles": ["Co-Lead of Generative AI in a university club"],
    "target_window": "May–June 2027",
    "preferred_duration": "Exactly 2 months",
    "github_url": "https://github.com/saniyakumari2007",
}


# ---------------------------------------------------------------------------
# OAuth Manager tests
# ---------------------------------------------------------------------------
def test_oauth_rejects_send_or_broad_scopes(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Forbidden"):
        GmailOAuthManager(
            credentials_file=tmp_path / "creds.json",
            token_file=tmp_path / "token.json",
            scopes=("https://www.googleapis.com/auth/gmail.send",),
        )
    assert all("gmail.send" not in s for s in GMAIL_MIN_SCOPES)


def test_oauth_missing_credentials_and_token_status(tmp_path: Path) -> None:
    mgr = GmailOAuthManager(
        credentials_file=tmp_path / "missing_creds.json",
        token_file=tmp_path / "missing_token.json",
    )
    status = mgr.get_status()
    assert status.connected is False
    assert status.credentials_file_exists is False
    assert status.token_file_exists is False

    with pytest.raises(GmailAuthError, match="OAuth client file not found"):
        mgr.connect_interactive()

    with pytest.raises(GmailAuthError, match="Gmail is not connected"):
        mgr.get_valid_credentials()


def test_oauth_token_refresh_revoked_and_disconnect(tmp_path: Path) -> None:
    token_path = tmp_path / "token.json"
    token_path.write_text(
        json.dumps(
            {
                "token": "ya29.fake_access_token_value",
                "refresh_token": "1//fake_refresh_token_value",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "fake-client-id.apps.googleusercontent.com",
                "client_secret": "GOCSPX-fake-client-secret",
                "scopes": list(GMAIL_MIN_SCOPES),
                "expiry": (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        ),
        encoding="utf-8",
    )
    mgr = GmailOAuthManager(
        credentials_file=tmp_path / "creds.json",
        token_file=token_path,
    )

    # Status without refresh shows expired / needs_reauth and NEVER exposes tokens
    st_exp = mgr.get_status(attempt_refresh=False)
    assert st_exp.connected is False
    assert st_exp.needs_reauth is True
    assert "fake_access_token" not in st_exp.model_dump_json()
    assert "fake_refresh_token" not in st_exp.model_dump_json()

    # Revoked refresh token raises clean GmailAuthError
    with patch("google.oauth2.credentials.Credentials.refresh", side_effect=RefreshError("revoked")):
        with pytest.raises(GmailAuthError, match="expired or was revoked"):
            mgr.get_valid_credentials(auto_refresh=True)

    # Successful refresh updates token file
    def _fake_refresh(self_creds, _req) -> None:
        self_creds.token = "ya29.refreshed_access_token"
        self_creds.expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).replace(tzinfo=None)

    with patch("google.oauth2.credentials.Credentials.refresh", autospec=True, side_effect=_fake_refresh):
        creds = mgr.get_valid_credentials(auto_refresh=True)
        assert creds.valid is True
        st_ok = mgr.get_status(attempt_refresh=False)
        assert st_ok.connected is True

    # Disconnect deletes token file cleanly
    assert mgr.disconnect() is True
    assert token_path.exists() is False


# ---------------------------------------------------------------------------
# GmailClient tests (mocked Google API service)
# ---------------------------------------------------------------------------
def test_gmail_client_draft_crud_confirm_delete_and_thread_read(tmp_path: Path) -> None:
    svc = MagicMock()
    svc.users().drafts().create().execute.return_value = {
        "id": "r_draft_1",
        "message": {"id": "m_1", "threadId": "t_1"},
    }
    svc.users().drafts().update().execute.return_value = {
        "id": "r_draft_1",
        "message": {"id": "m_2", "threadId": "t_1"},
    }
    svc.users().drafts().list().execute.return_value = {"drafts": [{"id": "r_draft_1"}]}
    encoded_body = base64.urlsafe_b64encode(b"Hello Ananya").decode("ascii")
    svc.users().drafts().get().execute.return_value = {
        "id": "r_draft_1",
        "message": {
            "id": "m_2",
            "threadId": "t_1",
            "payload": {
                "mimeType": "text/plain",
                "headers": [
                    {"name": "To", "value": "ananya@acme.in"},
                    {"name": "Subject", "value": "Summer 2027 Internship"},
                ],
                "body": {"data": encoded_body},
            },
        },
    }
    svc.users().threads().get().execute.return_value = {
        "messages": [
            {
                "id": "m_sent",
                "threadId": "t_1",
                "labelIds": ["SENT"],
                "snippet": "My inquiry",
                "payload": {"headers": [{"name": "From", "value": "saniya@vitap.example"}]},
            },
            {
                "id": "m_reply",
                "threadId": "t_1",
                "labelIds": ["INBOX"],
                "snippet": "Thanks, please apply here.",
                "payload": {"headers": [{"name": "From", "value": "ananya@acme.in"}]},
            },
        ]
    }

    mgr = GmailOAuthManager(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json")
    client = GmailClient(mgr, min_interval_sec=0.0, max_retries=0, service=svc)

    # Never exposes send_message
    assert not hasattr(client, "send_message")

    d = client.create_draft(recipient="ananya@acme.in", subject="Subj", body="Body")
    assert d.gmail_draft_id == "r_draft_1"

    d_upd = client.update_draft(
        gmail_draft_id="r_draft_1", recipient="ananya@acme.in", subject="Subj 2", body="Body 2"
    )
    assert d_upd.gmail_message_id == "m_2"

    listed = client.list_drafts()
    assert len(listed) == 1 and listed[0].body == "Hello Ananya"

    with pytest.raises(ValueError, match="Explicit confirmation"):
        client.delete_draft("r_draft_1", confirm=False)
    assert client.delete_draft("r_draft_1", confirm=True) is True

    msgs = client.get_thread_messages("t_1")
    assert len(msgs) == 2
    assert msgs[0].is_sent_by_user is True
    assert msgs[1].is_sent_by_user is False


def test_gmail_client_handles_api_errors(tmp_path: Path) -> None:
    svc = MagicMock()
    svc.users().drafts().list().execute.side_effect = RuntimeError("network down")
    mgr = GmailOAuthManager(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json")
    client = GmailClient(mgr, min_interval_sec=0.0, max_retries=0, service=svc)
    with pytest.raises(GmailClientError, match="network down"):
        client.list_drafts()


# ---------------------------------------------------------------------------
# Email generator tests
# ---------------------------------------------------------------------------
def test_email_generator_uses_real_profile_and_flags_missing_info() -> None:
    draft_full = generate_template_email(
        email_type="research_internship_inquiry",
        profile=USER_PROFILE,
        company={"name": "DRDO CAIR", "ai_ml_activities": "Multi-agent AI and NLP"},
        recruiter={"name": "Dr. Kavita Menon", "role": "University Internship Coordinator"},
        opportunity={"position": "Summer Research Intern"},
        recipient_email="internships@drdo.example",
        recipient_source="recruiter_public_email",
    )
    assert "VIT-AP University" in draft_full.body
    assert "GENESIS" in draft_full.body
    assert "May–June 2027" in draft_full.body
    assert draft_full.missing_fields == []

    # Missing recruiter & recipient email -> flagged cleanly, never fabricated
    draft_missing = generate_template_email(
        email_type="internship_inquiry",
        profile=USER_PROFILE,
        company={"name": "Sparse Labs"},
    )
    assert "recruiter_name" in draft_missing.missing_fields
    assert "verified_recipient_email" in draft_missing.missing_fields
    assert draft_missing.recipient == ""


def test_nvidia_email_generator_falls_back_on_invalid_json() -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "BAD JSON"}}]})

    gen = NvidiaEmailGenerator(
        "nvapi-test123456",
        min_interval_sec=0.0,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    draft = gen.generate(
        email_type="technical_internship_interest",
        profile=USER_PROFILE,
        company={"name": "Noida AI"},
        recipient_email="hr@noidaai.example",
    )
    assert draft.generation_method == "template_fallback"
    assert "VIT-AP University" in draft.body
