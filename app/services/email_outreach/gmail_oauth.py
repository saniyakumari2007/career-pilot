"""Secure Google Gmail OAuth 2.0 manager using minimum required scopes.

Security guarantees:
- Requests ONLY `gmail.readonly` and `gmail.compose` (never `gmail.send`).
- Stores OAuth client secrets and tokens outside Git (`.secrets/`).
- Never logs or returns raw access tokens, refresh tokens, or client secrets.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from app.config.settings import PROJECT_ROOT
from app.services.email_outreach.schemas import GmailConnectionStatus
from app.utils.security import redact_secrets

# Minimum necessary permissions: read threads/replies + compose/manage drafts (NO gmail.send).
GMAIL_MIN_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
)


class GmailAuthError(RuntimeError):
    """Raised when Gmail OAuth configuration, consent, or token refresh fails."""


def _resolve_path(raw_path: str | Path) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (PROJECT_ROOT / p)


class GmailOAuthManager:
    """Manages OAuth 2.0 credentials, refresh lifecycle, and safe disconnection."""

    def __init__(
        self,
        *,
        credentials_file: str | Path = ".secrets/gmail_credentials.json",
        token_file: str | Path = ".secrets/gmail_token.json",
        scopes: tuple[str, ...] = GMAIL_MIN_SCOPES,
    ) -> None:
        for s in scopes:
            if s.endswith("/gmail.send") or s == "https://mail.google.com/":
                raise ValueError(
                    f"Forbidden broad/send Gmail scope '{s}'. Only readonly/compose scopes are permitted."
                )
        self._credentials_path = _resolve_path(credentials_file)
        self._token_path = _resolve_path(token_file)
        self._scopes = tuple(scopes)

    @property
    def credentials_path(self) -> Path:
        return self._credentials_path

    @property
    def token_path(self) -> Path:
        return self._token_path

    def load_credentials(self) -> Credentials | None:
        """Load stored OAuth credentials from token file without exposing secrets."""
        if not self._token_path.exists():
            return None
        try:
            creds = Credentials.from_authorized_user_file(
                str(self._token_path), scopes=list(self._scopes)
            )
            return creds
        except (ValueError, json.JSONDecodeError, OSError) as exc:
            raise GmailAuthError(
                redact_secrets(f"Stored Gmail token file is unreadable or invalid: {exc}")
            ) from exc

    def _save_credentials(self, creds: Credentials) -> None:
        self._token_path.parent.mkdir(parents=True, exist_ok=True)
        self._token_path.write_text(creds.to_json(), encoding="utf-8")

    def get_valid_credentials(self, *, auto_refresh: bool = True) -> Credentials:
        """Return valid non-expired OAuth credentials, refreshing if needed."""
        creds = self.load_credentials()
        if creds is None:
            raise GmailAuthError(
                "Gmail is not connected. Complete OAuth authentication first."
            )
        if creds.valid:
            return creds

        if creds.expired and creds.refresh_token and auto_refresh:
            try:
                creds.refresh(Request())
                self._save_credentials(creds)
                return creds
            except RefreshError as exc:
                raise GmailAuthError(
                    "Gmail OAuth token expired or was revoked. Please reconnect Gmail."
                ) from exc
            except Exception as exc:
                raise GmailAuthError(
                    redact_secrets(f"Failed to refresh Gmail token: {exc}")
                ) from exc

        raise GmailAuthError(
            "Gmail credentials are expired or missing a refresh token. Please reconnect Gmail."
        )

    def connect_interactive(self, *, port: int = 0) -> Credentials:
        """Run local browser OAuth 2.0 consent flow and persist token JSON outside Git."""
        if not self._credentials_path.exists():
            raise GmailAuthError(
                f"Google OAuth client file not found at '{self._credentials_path.name}'. "
                "Download Desktop App OAuth JSON from Google Cloud Console and place it at GMAIL_CREDENTIALS_FILE."
            )
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self._credentials_path),
                scopes=list(self._scopes),
            )
            creds = flow.run_local_server(
                port=port,
                access_type="offline",
                prompt="consent",
            )
            self._save_credentials(creds)
            return creds
        except Exception as exc:
            raise GmailAuthError(
                redact_secrets(f"Gmail OAuth flow failed: {exc}")
            ) from exc

    def disconnect(self) -> bool:
        """Remove locally cached OAuth token file cleanly."""
        if self._token_path.exists():
            self._token_path.unlink()
            return True
        return False

    def get_status(self, *, attempt_refresh: bool = False) -> GmailConnectionStatus:
        """Return safe connection status for dashboard display (zero raw tokens)."""
        creds_exists = self._credentials_path.exists()
        token_exists = self._token_path.exists()
        if not token_exists:
            msg = (
                "Ready to connect (OAuth client JSON found)."
                if creds_exists
                else "OAuth client credentials JSON not configured."
            )
            return GmailConnectionStatus(
                credentials_file_exists=creds_exists,
                token_file_exists=False,
                connected=False,
                status_message=msg,
            )

        try:
            creds = self.load_credentials()
        except GmailAuthError as exc:
            return GmailConnectionStatus(
                credentials_file_exists=creds_exists,
                token_file_exists=True,
                connected=False,
                needs_reauth=True,
                status_message=str(exc),
            )

        assert creds is not None
        expiry: datetime | None = creds.expiry
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)

        if creds.expired:
            if attempt_refresh and creds.refresh_token:
                try:
                    creds = self.get_valid_credentials(auto_refresh=True)
                    expiry = creds.expiry
                    if expiry is not None and expiry.tzinfo is None:
                        expiry = expiry.replace(tzinfo=timezone.utc)
                except GmailAuthError as exc:
                    return GmailConnectionStatus(
                        credentials_file_exists=creds_exists,
                        token_file_exists=True,
                        connected=False,
                        needs_reauth=True,
                        scopes=list(creds.scopes or []),
                        token_expiry=expiry,
                        status_message=str(exc),
                    )
            else:
                return GmailConnectionStatus(
                    credentials_file_exists=creds_exists,
                    token_file_exists=True,
                    connected=False,
                    needs_reauth=True,
                    scopes=list(creds.scopes or []),
                    token_expiry=expiry,
                    status_message="Token expired; refresh or reconnect required.",
                )

        return GmailConnectionStatus(
            credentials_file_exists=creds_exists,
            token_file_exists=True,
            connected=bool(creds.valid),
            needs_reauth=not bool(creds.valid),
            scopes=list(creds.scopes or self._scopes),
            token_expiry=expiry,
            status_message="Connected via OAuth 2.0 (readonly + compose).",
        )
