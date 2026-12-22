"""Unit tests for AI structured JSON validation, retry, fallback, and idempotency."""

import json
from datetime import date

import pytest

from study_mentor.ai_client import AIClient, AIValidationError
from study_mentor.config import MentorConfig
from study_mentor.runners import run_daily
from study_mentor.schemas import (
    DailyMentorLogItem,
    MentorMemoryState,
    SprintSnapshot,
    SprintSnapshotTopic,
    TopicItem,
)


def _dummy_config() -> MentorConfig:
    return MentorConfig(
        notion_token="ntn_test",
        topics_db_id="db-topics",
        modules_db_id="db-mods",
        sessions_db_id="db-sess",
        flashcards_db_id="db-cards",
        exams_db_id="db-exams",
        mentor_logs_db_id="db-logs",
        mentor_memory_db_id="db-mem",
        ai_provider="gemini",
        ai_model="gemini-flash-latest",
        ai_weekly_model="gemini-flash-latest",
        gemini_api_key="test-key",
        openai_api_key="",
        timezone_name="Asia/Dhaka",
        daily_point_cap=6,
        minimum_day_points=2,
        bonus_extra_points=3,
        flashcard_cap=15,
        plan_start_date=date(2026, 12, 1),
        plan_end_date=date(2027, 12, 31),
        telegram_bot_token="",
        telegram_chat_id="",
        discord_webhook_url="",
    )


def test_invalid_llm_output_retries_once_then_raises_for_fallback() -> None:
    calls = 0

    def bad_llm(prompt: str, **kwargs) -> str:
        nonlocal calls
        calls += 1
        return "NOT VALID JSON AT ALL {"

    client = AIClient(_dummy_config(), llm_fn=bad_llm)
    with pytest.raises(AIValidationError):
        client.generate_daily_plan(
            payload={"test": True},
            candidate_ids={"t1"},
            point_cap=6,
            today=date(2026, 12, 23),
            mode="normal",
        )
    assert calls == 2  # initial attempt + 1 retry


def test_cap_violation_triggers_retry_and_succeeds_on_second_attempt() -> None:
    calls = 0

    def flaky_llm(prompt: str, **kwargs) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            # Violates point_cap=6 (4 + 4 = 8)
            return json.dumps(
                {
                    "tone_mode": "Strategist",
                    "selected_topics": [
                        {"topic_id": "t1", "title": "A", "block_type": "Deep hour", "effort_points": 4, "reason": "r"},
                        {"topic_id": "t2", "title": "B", "block_type": "Supporting", "effort_points": 4, "reason": "r"},
                    ],
                    "coaching_message": "Keep going",
                }
            )
        return json.dumps(
            {
                "tone_mode": "Strategist",
                "selected_topics": [
                    {"topic_id": "t1", "title": "A", "block_type": "Deep hour", "effort_points": 3, "reason": "r"},
                    {"topic_id": "t2", "title": "B", "block_type": "Supporting", "effort_points": 2, "reason": "r"},
                ],
                "coaching_message": "Solid 5-point plan.",
            }
        )

    client = AIClient(_dummy_config(), llm_fn=flaky_llm)
    plan = client.generate_daily_plan(
        payload={"test": True},
        candidate_ids={"t1", "t2"},
        point_cap=6,
        today=date(2026, 12, 23),
        mode="normal",
    )
    assert calls == 2
    assert sum(t.effort_points for t in plan.selected_topics) == 5


class _FakeNotion:
    def __init__(self, existing_log: DailyMentorLogItem | None = None) -> None:
        self.existing_log = existing_log
        self.upserted_logs: list[dict] = []
        self.saved_memories: list[dict] = []
        self.topic_updates: list[dict] = []

    def check_schema(self, config):
        from study_mentor.notion_client import SchemaCheckReport

        return SchemaCheckReport(ok=True, topics_status_type="status", databases=[])

    def fetch_topics(self, db_id: str) -> list[TopicItem]:
        return [
            TopicItem(id="t1", title="Indexing", effort_points=3, status="Not started"),
            TopicItem(id="t2", title="Transactions", effort_points=3, status="Not started"),
            TopicItem(id="t3", title="Locks", effort_points=2, status="Not started"),
        ]

    def fetch_modules(self, db_id: str):
        return []

    def fetch_recent_sessions(self, db_id: str, since_date: date):
        return []

    def fetch_flashcards(self, db_id: str):
        return []

    def fetch_weekly_exams(self, db_id: str):
        return []

    def fetch_recent_mentor_logs(self, db_id: str, since_date: date):
        return []

    def find_mentor_log_for_date(self, db_id: str, target_date: date):
        return self.existing_log

    def fetch_mentor_memory(self, db_id: str):
        return MentorMemoryState(
            page_id="mem-1",
            current_streak=3,
            last_sprint_snapshot=SprintSnapshot(
                date=date.today().isoformat(),
                mode="Normal",
                planned_points=3,
                topics=[SprintSnapshotTopic(id="t1", title="Indexing", effort_points=3)],
            ),
        )

    def update_topic_schedule(self, topic_id: str, **kwargs):
        self.topic_updates.append({"topic_id": topic_id, **kwargs})

    def upsert_daily_mentor_log(self, db_id: str, **kwargs) -> str:
        self.upserted_logs.append(kwargs)
        return kwargs.get("existing_log_id") or "new-log-id"

    def save_mentor_memory(self, db_id: str, memory, **kwargs) -> str:
        self.saved_memories.append(kwargs)
        return "mem-1"


def test_run_daily_falls_back_cleanly_on_invalid_ai_and_is_idempotent() -> None:
    cfg = _dummy_config()
    existing = DailyMentorLogItem(
        id="existing-log-123",
        title="2026-12-22 — Score 85 [Normal]",
        log_date=date.today(),
        daily_score=85,
        planned_points=3,
        completed_points=3,
    )
    notion = _FakeNotion(existing_log=existing)
    ai = AIClient(cfg, llm_fn=lambda *a, **kw: "INVALID")

    rc = run_daily(cfg, notion, ai, mode="normal", dry_run=False)
    assert rc == 0
    assert len(notion.upserted_logs) == 1
    # Same-day rerun updates existing log instead of creating a duplicate
    assert notion.upserted_logs[0]["existing_log_id"] == "existing-log-123"
    # Streak is NOT double-incremented on same-day rerun
    assert notion.saved_memories[0]["current_streak"] == 3
