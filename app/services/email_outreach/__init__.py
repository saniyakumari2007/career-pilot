"""Milestone 4: Gmail OAuth & Intelligent Email Outreach System."""

from app.services.email_outreach.gmail_client import GmailClient, GmailClientError
from app.services.email_outreach.gmail_oauth import (
    GMAIL_MIN_SCOPES,
    GmailAuthError,
    GmailOAuthManager,
)
from app.services.email_outreach.pipeline import EmailOutreachEngine
from app.services.email_outreach.schemas import (
    EmailOutreachRunResult,
    GeneratedEmailDraft,
    GmailConnectionStatus,
    GmailDraftData,
    GmailThreadMessage,
)

__all__ = [
    "EmailOutreachEngine",
    "EmailOutreachRunResult",
    "GMAIL_MIN_SCOPES",
    "GeneratedEmailDraft",
    "GmailAuthError",
    "GmailClient",
    "GmailClientError",
    "GmailConnectionStatus",
    "GmailDraftData",
    "GmailOAuthManager",
    "GmailThreadMessage",
]
