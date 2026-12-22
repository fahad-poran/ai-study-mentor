"""Configuration and environment loading for Dynamic AI Study Mentor."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

# Pinned Notion API version; all endpoints and payloads match 2022-06-28
# (/v1/databases/{id}, /v1/databases/{id}/query, /v1/pages, /v1/blocks/{id}/children).
NOTION_API_VERSION = "2022-06-28"

DEFAULT_GEMINI_MODEL = "gemini-3-flash-preview"
FALLBACK_GEMINI_MODELS = [
    "gemini-3-flash-preview",
    "gemini-flash-latest",
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
]
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"

DEFAULT_TIMEZONE = "Asia/Dhaka"
DEFAULT_DAILY_POINT_CAP = 6
DEFAULT_MINIMUM_DAY_POINTS = 2
DEFAULT_BONUS_EXTRA_POINTS = 3
DEFAULT_FLASHCARD_CAP = 15

DEFAULT_PLAN_START_DATE = "2026-12-01"
DEFAULT_PLAN_END_DATE = "2027-12-31"

MASTERY_LEVELS = [
    "Not started",
    "Seen",
    "Explained from memory",
    "Applied in lab",
    "Proven in exam",
]
MASTERY_RANK = {level: idx for idx, level in enumerate(MASTERY_LEVELS)}


@dataclass(frozen=True)
class MentorConfig:
    """Runtime configuration resolved from environment variables."""

    notion_token: str
    topics_db_id: str
    modules_db_id: str
    sessions_db_id: str
    flashcards_db_id: str
    exams_db_id: str
    mentor_logs_db_id: str
    mentor_memory_db_id: str

    ai_provider: str
    ai_model: str
    ai_weekly_model: str
    gemini_api_key: str
    openai_api_key: str

    timezone_name: str
    daily_point_cap: int
    minimum_day_points: int
    bonus_extra_points: int
    flashcard_cap: int
    plan_start_date: date
    plan_end_date: date

    telegram_bot_token: str
    telegram_chat_id: str
    discord_webhook_url: str

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _load_dotenv_if_present() -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def load_config() -> MentorConfig:
    """Load configuration from environment variables."""
    _load_dotenv_if_present()
    provider = _env("AI_PROVIDER", "gemini").lower()
    if provider not in ("gemini", "openai"):
        provider = "gemini"

    default_model = (
        DEFAULT_GEMINI_MODEL if provider == "gemini" else DEFAULT_OPENAI_MODEL
    )
    ai_model = _env("AI_MODEL") or _env("GEMINI_MODEL") or default_model
    ai_weekly_model = _env("AI_WEEKLY_MODEL") or ai_model

    gemini_key = _env("GEMINI_API_KEY") or _env("GEMINI_FREE_API_KEY")
    openai_key = _env("OPENAI_API_KEY")

    return MentorConfig(
        notion_token=_env("NOTION_TOKEN"),
        topics_db_id=_env("NOTION_TOPICS_DB_ID"),
        modules_db_id=_env("NOTION_MODULES_DB_ID"),
        sessions_db_id=_env("NOTION_SESSIONS_DB_ID"),
        flashcards_db_id=_env("NOTION_FLASHCARDS_DB_ID"),
        exams_db_id=_env("NOTION_EXAMS_DB_ID"),
        mentor_logs_db_id=_env("NOTION_MENTOR_LOGS_DB_ID"),
        mentor_memory_db_id=_env("NOTION_MENTOR_MEMORY_DB_ID"),
        ai_provider=provider,
        ai_model=ai_model,
        ai_weekly_model=ai_weekly_model,
        gemini_api_key=gemini_key,
        openai_api_key=openai_key,
        timezone_name=_env("MENTOR_TIMEZONE", DEFAULT_TIMEZONE),
        daily_point_cap=_env_int("DAILY_POINT_CAP", DEFAULT_DAILY_POINT_CAP),
        minimum_day_points=_env_int("MINIMUM_DAY_POINTS", DEFAULT_MINIMUM_DAY_POINTS),
        bonus_extra_points=_env_int("BONUS_EXTRA_POINTS", DEFAULT_BONUS_EXTRA_POINTS),
        flashcard_cap=_env_int("FLASHCARD_CAP", DEFAULT_FLASHCARD_CAP),
        plan_start_date=date.fromisoformat(
            _env("PLAN_START_DATE", DEFAULT_PLAN_START_DATE)
        ),
        plan_end_date=date.fromisoformat(_env("PLAN_END_DATE", DEFAULT_PLAN_END_DATE)),
        telegram_bot_token=_env("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=_env("TELEGRAM_CHAT_ID"),
        discord_webhook_url=_env("DISCORD_WEBHOOK_URL"),
    )
