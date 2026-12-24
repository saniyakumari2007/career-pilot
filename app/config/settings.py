"""Environment-based application settings powered by Pydantic Settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.utils.security import mask_secret

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_LOGS_DIR = PROJECT_ROOT / "logs"
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "career_pilot.db"


class Settings(BaseSettings):
    """Strongly typed configuration loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application metadata
    app_name: str = "CAREER PILOT"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = False
    app_timezone: str = "Asia/Kolkata"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Paths & persistence
    data_dir: Path = Field(default=DEFAULT_DATA_DIR)
    logs_dir: Path = Field(default=DEFAULT_LOGS_DIR)
    database_url: str = Field(
        default=f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
        description="SQLAlchemy URL (SQLite locally, PostgreSQL-compatible for cloud).",
    )

    # Safety & human-in-the-loop approval gates
    outbound_actions_enabled: bool = False
    require_approval_for_email: bool = True
    require_approval_for_linkedin: bool = True
    require_approval_for_applications: bool = True
    require_approval_for_resume_edits: bool = True
    system_paused_default: bool = False

    # LLM providers (Milestone 2+)
    nvidia_api_key: str | None = None
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "meta/llama-3.3-70b-instruct"

    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"

    # Search providers (Milestone 2+)
    tavily_api_key: str | None = None
    serper_api_key: str | None = None

    # Discovery Engine tuning (Milestone 2)
    discovery_mock_mode: bool = False
    discovery_min_request_interval_sec: float = 0.5
    discovery_max_retries: int = 3
    discovery_timeout_sec: float = 20.0
    discovery_stale_days: int = 14
    discovery_expiring_soon_days: int = 7

    # Gmail OAuth 2.0 (Milestone 4+)
    gmail_credentials_file: str = ".secrets/gmail_credentials.json"
    gmail_token_file: str = ".secrets/gmail_token.json"

    # LinkedIn Networking Assistant (Milestone 5+)
    linkedin_connection_note_max_chars: int = Field(default=300, ge=100, le=300)
    linkedin_message_max_chars: int = Field(default=1200, ge=200, le=5000)
    linkedin_followup_interval_days: int = Field(default=7, ge=1, le=90)

    # Application Assistant (Milestone 6+)
    application_reminder_days: str = "7,3,1,0"

    # LangGraph & APScheduler (Milestone 9)
    scheduler_enabled: bool = True
    scheduler_max_concurrent_workflows: int = Field(default=1, ge=1, le=4)
    workflow_max_retries: int = Field(default=2, ge=0, le=5)
    workflow_retry_delay_sec: float = Field(default=1.0, ge=0.0, le=60.0)
    workflow_timeout_sec: int = Field(default=300, ge=30, le=3600)
    daily_workflow_execution_limit: int = Field(default=10, ge=1, le=100)

    # Security, Free-Tier Quotas & Backups (Milestone 10)
    dashboard_auth_enabled: bool = False
    dashboard_username: str = "admin"
    dashboard_password_hash: str = ""
    max_upload_mb: int = Field(default=10, ge=1, le=50)
    tavily_monthly_quota: int = Field(default=1000, ge=10, le=100000)
    nvidia_daily_call_limit: int = Field(default=200, ge=5, le=10000)
    backup_retention_count: int = Field(default=7, ge=1, le=90)

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def ensure_directories(self) -> None:
        """Create required runtime directories safely."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def configured_secrets(self) -> tuple[str, ...]:
        """Return raw non-empty secret strings exclusively for log redaction."""
        raw = (
            self.nvidia_api_key,
            self.groq_api_key,
            self.tavily_api_key,
            self.serper_api_key,
        )
        return tuple(v for v in raw if v and len(v) >= 6)

    def safe_summary(self) -> dict[str, object]:
        """Return configuration snapshot safe for UI display and logs (secrets masked)."""
        return {
            "app_name": self.app_name,
            "app_env": self.app_env,
            "app_timezone": self.app_timezone,
            "log_level": self.log_level,
            "database_backend": "SQLite" if self.is_sqlite else "PostgreSQL / External",
            "database_target": self.database_url
            if self.is_sqlite
            else self._masked_database_url(),
            "outbound_actions_enabled": self.outbound_actions_enabled,
            "require_approval_for_email": self.require_approval_for_email,
            "require_approval_for_linkedin": self.require_approval_for_linkedin,
            "require_approval_for_applications": self.require_approval_for_applications,
            "require_approval_for_resume_edits": self.require_approval_for_resume_edits,
            "nvidia_api_key": mask_secret(self.nvidia_api_key),
            "nvidia_model": self.nvidia_model,
            "groq_api_key": mask_secret(self.groq_api_key),
            "tavily_api_key": mask_secret(self.tavily_api_key),
            "serper_api_key": mask_secret(self.serper_api_key),
            "gmail_credentials_configured": Path(self.gmail_credentials_file).exists(),
            "gmail_token_configured": Path(self.gmail_token_file).exists(),
        }

    def _masked_database_url(self) -> str:
        """Hide credentials when displaying a non-SQLite database URL."""
        if "@" in self.database_url and "://" in self.database_url:
            scheme, rest = self.database_url.split("://", 1)
            _, host_part = rest.rsplit("@", 1)
            return f"{scheme}://****@{host_part}"
        return self.database_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    settings = Settings()
    settings.ensure_directories()
    return settings
