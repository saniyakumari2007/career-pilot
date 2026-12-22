"""Official Gmail API client for drafts and read-only thread inspection.

IMPORTANT: This client NEVER exposes a `send_message` method. It only creates,
updates, lists, and deletes drafts, and reads authorized message/thread metadata.
"""

from __future__ import annotations

import base64
from email.message import EmailMessage
from typing import Any

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.services.discovery.http_utils import RateLimiter, retry_with_backoff
from app.services.email_outreach.gmail_oauth import GmailAuthError, GmailOAuthManager
from app.services.email_outreach.schemas import GmailDraftData, GmailThreadMessage
from app.utils.security import redact_secrets

_RETRYABLE_GMAIL_CODES = frozenset({429, 500, 502, 503, 504})


class GmailClientError(RuntimeError):
    """Raised when a Gmail API operation fails."""


def _encode_raw_email(*, to: str, subject: str, body: str, thread_id: str = "") -> dict[str, Any]:
    msg = EmailMessage()
    msg["To"] = to.strip()
    msg["Subject"] = subject.strip()
    msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    payload: dict[str, Any] = {"raw": raw}
    if thread_id.strip():
        payload["threadId"] = thread_id.strip()
    return payload


def _extract_headers(headers: list[dict[str, str]]) -> dict[str, str]:
    return {h.get("name", "").lower(): h.get("value", "") for h in headers}


def _decode_plain_body(payload: dict[str, Any]) -> str:
    body_data = (payload.get("body") or {}).get("data")
    if body_data:
        try:
            return base64.urlsafe_b64decode(body_data.encode("ascii")).decode("utf-8", errors="replace")
        except Exception:
            return ""
    for part in payload.get("parts") or []:
        if part.get("mimeType") == "text/plain":
            text = _decode_plain_body(part)
            if text:
                return text
    return ""


class GmailClient:
    """Rate-limited, retry-bounded Gmail API wrapper (drafts + read-only threads)."""

    def __init__(
        self,
        oauth_manager: GmailOAuthManager,
        *,
        min_interval_sec: float = 0.25,
        max_retries: int = 3,
        service: Any = None,
    ) -> None:
        self._oauth = oauth_manager
        self._rate_limiter = RateLimiter(min_interval_sec=min_interval_sec)
        self._max_retries = max_retries
        self._injected_service = service

    def _service(self) -> Any:
        if self._injected_service is not None:
            return self._injected_service
        creds = self._oauth.get_valid_credentials(auto_refresh=True)
        return build("gmail", "v1", credentials=creds, cache_discovery=False)

    def _execute(self, fn: Any) -> Any:
        def _call() -> Any:
            self._rate_limiter.wait()
            try:
                return fn()
            except HttpError as exc:
                status = getattr(exc.resp, "status", None)
                if status in _RETRYABLE_GMAIL_CODES:
                    raise TimeoutError(f"Retryable Gmail HTTP {status}") from exc
                raise

        try:
            return retry_with_backoff(
                _call,
                max_retries=self._max_retries,
                retryable_exceptions=(TimeoutError, ConnectionError),
            )
        except GmailAuthError:
            raise
        except HttpError as exc:
            status = getattr(exc.resp, "status", "unknown")
            raise GmailClientError(
                redact_secrets(f"Gmail API error (HTTP {status}).")
            ) from exc
        except Exception as exc:
            raise GmailClientError(
                redact_secrets(f"Gmail API request failed: {exc}")
            ) from exc

    def get_profile_email(self) -> str:
        svc = self._service()
        profile = self._execute(lambda: svc.users().getProfile(userId="me").execute())
        return str(profile.get("emailAddress") or "")

    def create_draft(
        self,
        *,
        recipient: str,
        subject: str,
        body: str,
        thread_id: str = "",
    ) -> GmailDraftData:
        svc = self._service()
        msg_payload = _encode_raw_email(
            to=recipient, subject=subject, body=body, thread_id=thread_id
        )
        res = self._execute(
            lambda: svc.users().drafts().create(userId="me", body={"message": msg_payload}).execute()
        )
        msg_obj = res.get("message") or {}
        return GmailDraftData(
            gmail_draft_id=str(res.get("id") or ""),
            gmail_message_id=str(msg_obj.get("id") or ""),
            gmail_thread_id=str(msg_obj.get("threadId") or thread_id),
            recipient=recipient,
            subject=subject,
            body=body,
        )

    def update_draft(
        self,
        *,
        gmail_draft_id: str,
        recipient: str,
        subject: str,
        body: str,
        thread_id: str = "",
    ) -> GmailDraftData:
        if not gmail_draft_id.strip():
            raise ValueError("gmail_draft_id is required to update a Gmail draft.")
        svc = self._service()
        msg_payload = _encode_raw_email(
            to=recipient, subject=subject, body=body, thread_id=thread_id
        )
        res = self._execute(
            lambda: svc.users()
            .drafts()
            .update(userId="me", id=gmail_draft_id, body={"message": msg_payload})
            .execute()
        )
        msg_obj = res.get("message") or {}
        return GmailDraftData(
            gmail_draft_id=str(res.get("id") or gmail_draft_id),
            gmail_message_id=str(msg_obj.get("id") or ""),
            gmail_thread_id=str(msg_obj.get("threadId") or thread_id),
            recipient=recipient,
            subject=subject,
            body=body,
        )

    def list_drafts(self, *, max_results: int = 20) -> list[GmailDraftData]:
        svc = self._service()
        res = self._execute(
            lambda: svc.users().drafts().list(userId="me", maxResults=max_results).execute()
        )
        drafts: list[GmailDraftData] = []
        for item in res.get("drafts") or []:
            did = str(item.get("id") or "")
            if not did:
                continue
            detail = self._execute(
                lambda d=did: svc.users().drafts().get(userId="me", id=d, format="full").execute()
            )
            msg = detail.get("message") or {}
            payload = msg.get("payload") or {}
            hdrs = _extract_headers(payload.get("headers") or [])
            drafts.append(
                GmailDraftData(
                    gmail_draft_id=did,
                    gmail_message_id=str(msg.get("id") or ""),
                    gmail_thread_id=str(msg.get("threadId") or ""),
                    recipient=hdrs.get("to", ""),
                    subject=hdrs.get("subject", ""),
                    body=_decode_plain_body(payload),
                )
            )
        return drafts

    def delete_draft(self, gmail_draft_id: str, *, confirm: bool = False) -> bool:
        """Delete a Gmail draft ONLY when `confirm=True` is explicitly passed."""
        if not confirm:
            raise ValueError("Explicit confirmation (`confirm=True`) is required to delete a Gmail draft.")
        if not gmail_draft_id.strip():
            return False
        svc = self._service()
        self._execute(
            lambda: svc.users().drafts().delete(userId="me", id=gmail_draft_id).execute()
        )
        return True

    def get_thread_messages(self, gmail_thread_id: str) -> list[GmailThreadMessage]:
        """Retrieve messages in a thread to detect real replies or verified sending."""
        if not gmail_thread_id.strip():
            return []
        svc = self._service()
        thread = self._execute(
            lambda: svc.users().threads().get(userId="me", id=gmail_thread_id, format="metadata").execute()
        )
        messages: list[GmailThreadMessage] = []
        for msg in thread.get("messages") or []:
            labels = set(msg.get("labelIds") or [])
            hdrs = _extract_headers((msg.get("payload") or {}).get("headers") or [])
            messages.append(
                GmailThreadMessage(
                    gmail_message_id=str(msg.get("id") or ""),
                    gmail_thread_id=str(msg.get("threadId") or gmail_thread_id),
                    sender=hdrs.get("from", ""),
                    recipient=hdrs.get("to", ""),
                    subject=hdrs.get("subject", ""),
                    snippet=str(msg.get("snippet") or ""),
                    date_header=hdrs.get("date", ""),
                    is_sent_by_user=("SENT" in labels),
                )
            )
        return messages

    def search_relevant_messages(self, query: str, *, max_results: int = 10) -> list[GmailThreadMessage]:
        """Search authorized Gmail messages matching recruiter/internship queries."""
        svc = self._service()
        res = self._execute(
            lambda: svc.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
        )
        out: list[GmailThreadMessage] = []
        for item in res.get("messages") or []:
            mid = str(item.get("id") or "")
            if not mid:
                continue
            msg = self._execute(
                lambda m=mid: svc.users().messages().get(userId="me", id=m, format="metadata").execute()
            )
            labels = set(msg.get("labelIds") or [])
            hdrs = _extract_headers((msg.get("payload") or {}).get("headers") or [])
            out.append(
                GmailThreadMessage(
                    gmail_message_id=mid,
                    gmail_thread_id=str(msg.get("threadId") or ""),
                    sender=hdrs.get("from", ""),
                    recipient=hdrs.get("to", ""),
                    subject=hdrs.get("subject", ""),
                    snippet=str(msg.get("snippet") or ""),
                    date_header=hdrs.get("date", ""),
                    is_sent_by_user=("SENT" in labels),
                )
            )
        return out
