import json
import sys
from pathlib import Path
from typing import Any, Dict, List
from pydantic_settings import BaseSettings, SettingsConfigDict


def get_app_data_dir() -> Path:
    """
    Returns a writable user-level data directory so packaged .exe/.app builds
    never try to write inside read-only Program Files / Applications folders.
    """
    if getattr(sys, "frozen", False):
        base = Path.home() / ".interview-profiler-bot"
    else:
        base = Path("data")
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_templates_dir() -> Path:
    """Resolves app/templates reliably both in dev mode and inside PyInstaller bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(getattr(sys, "_MEIPASS")) / "app" / "templates"
        if candidate.exists():
            return candidate
    return Path(__file__).parent / "templates"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # AI Engine
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Bot Identity & Limits
    bot_display_name: str = "AI Interview Note-Taker"
    bot_background_mode: bool = True
    max_meeting_duration_minutes: int = 90
    join_early_seconds: int = 60
    empty_room_timeout_seconds: int = 45

    # Google Calendar Sync
    calendar_sync_enabled: bool = True
    google_calendar_id: str = "primary"
    calendar_trigger_keywords: str = "interview,screening,hiring,technical round"
    calendar_poll_interval_seconds: int = 60
    google_credentials_file: str = "secrets/google_credentials.json"
    google_token_file: str = "secrets/google_token.json"

    # Google Meet Optional Auth State
    meet_storage_state_file: str = "secrets/meet_auth_state.json"

    # SMTP Email Delivery
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_use_tls: bool = True
    smtp_username: str = ""
    smtp_password: str = ""
    email_from: str = ""
    email_recipients: str = ""

    # Transcription & Report Preferences
    transcript_style: str = "roman_urdu"  # roman_urdu | urdu_script | english_translated
    report_language: str = "English"

    # Server & Storage Paths
    host: str = "127.0.0.1"
    port: int = 8765
    data_dir: str = str(get_app_data_dir())
    jds_dir: str = str(get_app_data_dir() / "jds") if getattr(sys, "frozen", False) else "jds"
    recordings_dir: str = str(get_app_data_dir() / "recordings")
    reports_dir: str = str(get_app_data_dir() / "reports")

    @property
    def settings_json_path(self) -> Path:
        return Path(self.data_dir) / "settings.json"

    @property
    def trigger_keyword_list(self) -> List[str]:
        return [
            kw.strip().lower()
            for kw in self.calendar_trigger_keywords.split(",")
            if kw.strip()
        ]

    @property
    def default_email_recipients(self) -> List[str]:
        return [
            addr.strip()
            for addr in self.email_recipients.split(",")
            if addr.strip()
        ]

    def ensure_directories(self) -> None:
        for path_str in (
            self.data_dir,
            self.jds_dir,
            self.recordings_dir,
            self.reports_dir,
            str(Path(self.google_credentials_file).parent),
        ):
            Path(path_str).mkdir(parents=True, exist_ok=True)

    def load_ui_overrides(self) -> None:
        """Loads client-configured settings saved from the desktop UI."""
        self.ensure_directories()
        if not self.settings_json_path.exists():
            return
        try:
            overrides = json.loads(self.settings_json_path.read_text(encoding="utf-8"))
            for key, value in overrides.items():
                if hasattr(self, key) and value is not None:
                    setattr(self, key, value)
        except Exception:
            pass

    def save_ui_overrides(self, updates: Dict[str, Any]) -> None:
        """Persists client settings from the UI to settings.json and updates runtime config."""
        self.ensure_directories()
        current: Dict[str, Any] = {}
        if self.settings_json_path.exists():
            try:
                current = json.loads(self.settings_json_path.read_text(encoding="utf-8"))
            except Exception:
                current = {}

        allowed_fields = {
            "gemini_api_key",
            "gemini_model",
            "bot_display_name",
            "bot_background_mode",
            "max_meeting_duration_minutes",
            "join_early_seconds",
            "empty_room_timeout_seconds",
            "calendar_sync_enabled",
            "google_calendar_id",
            "calendar_trigger_keywords",
            "calendar_poll_interval_seconds",
            "smtp_host",
            "smtp_port",
            "smtp_use_tls",
            "smtp_username",
            "smtp_password",
            "email_from",
            "email_recipients",
            "transcript_style",
            "report_language",
        }
        for key, value in updates.items():
            if key in allowed_fields:
                setattr(self, key, value)
                current[key] = value

        self.settings_json_path.write_text(
            json.dumps(current, indent=2), encoding="utf-8"
        )


settings = Settings()
settings.load_ui_overrides()
