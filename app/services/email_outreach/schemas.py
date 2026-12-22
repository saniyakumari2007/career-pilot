"""Structured Pydantic v2 models for Gmail OAuth & Email Outreach."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

EmailCategory = Literal[
    "internship_inquiry",
    "recruiter_introduction",
    "technical_internship_interest",
    "research_internship_inquiry",
    "application_follow_up",
    "recruiter_reply",
]


class GmailConnectionStatus(BaseModel):
    """Safe OAuth connection status (never exposes access or refresh tokens)."""

    credentials_file_exists: bool
    token_file_exists: bool
    connected: bool
    needs_reauth: bool = False
    account_email: str = ""
    scopes: list[str] = Field(default_factory=list)
    token_expiry: datetime | None = None
    status_message: str = ""


class GmailDraftData(BaseModel):
    """Metadata and content of a Gmail draft (never implies sent)."""

    gmail_draft_id: str
    gmail_message_id: str = ""
    gmail_thread_id: str = ""
    recipient: str = ""
    subject: str = ""
    body: str = ""


class GmailThreadMessage(BaseModel):
    """Read-only summary of a Gmail message in an outreach thread."""

    gmail_message_id: str
    gmail_thread_id: str
    sender: str = ""
    recipient: str = ""
    subject: str = ""
    snippet: str = ""
    date_header: str = ""
    is_sent_by_user: bool = False


class GeneratedEmailDraft(BaseModel):
    """Personalized outreach email draft grounded strictly in stored CAREER PILOT evidence."""

    email_type: EmailCategory
    recipient: str = ""
    recipient_source: str = ""
    subject: str
    body: str
    missing_fields: list[str] = Field(default_factory=list)
    generation_method: Literal["nvidia_llm", "template_fallback"] = "template_fallback"


class EmailOutreachRunResult(BaseModel):
    """Factual summary of an EmailOutreachEngine operation."""

    email_record_id: str | None = None
    approval_request_id: str | None = None
    gmail_draft_id: str = ""
    status: str = ""
    duplicate_prevented: bool = False
    paused: bool = False
    errors: list[str] = Field(default_factory=list)
    execution_id: str | None = None
