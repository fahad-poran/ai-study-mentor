"""Unit tests for Notion schema auto-detection and briefing rendering."""

from datetime import date

from study_mentor.config import NOTION_API_VERSION, MentorConfig
from study_mentor.notion_client import NotionClient
from study_mentor.renderer import render_briefing_blocks, render_briefing_markdown
from study_mentor.schemas import (
    FlashcardItem,
    MentorPlanResponse,
    PaceForecast,
    ScoreBreakdown,
    SelectedTopic,
)


def test_check_schema_auto_detects_topics_status_type(monkeypatch) -> None:
    client = NotionClient("ntn_test")
    assert client.api_version == NOTION_API_VERSION

    def fake_get_db(db_id: str):
        if db_id == "db-topics":
            return {
                "properties": {
                    "Topic": {"type": "title"},
                    "Track": {"type": "select"},
                    "Status": {"type": "select"},  # select instead of status!
                    "Mastery": {"type": "select"},
                    "Scheduled": {"type": "date"},
                }
            }
        return {
            "properties": {
                "Module": {"type": "title"},
                "Start": {"type": "date"},
                "End": {"type": "date"},
                "Logged": {"type": "date"},
                "Date": {"type": "date"},
                "Front": {"type": "title"},
                "Back": {"type": "rich_text"},
                "Box": {"type": "number"},
                "Last reviewed": {"type": "date"},
                "Topic": {"type": "relation"},
                "Exam": {"type": "title"},
                "Week of": {"type": "date"},
                "Status": {"type": "status"},
                "Daily Score": {"type": "number"},
                "Planned Points": {"type": "number"},
                "Completed Points": {"type": "number"},
                "Mode": {"type": "select"},
                "Pace Forecast": {"type": "rich_text"},
                "Tone Mode": {"type": "select"},
                "Daily Point Cap": {"type": "number"},
                "Target End Date": {"type": "date"},
                "Current Streak": {"type": "number"},
                "Weekly Student Profile": {"type": "rich_text"},
            }
        }

    monkeypatch.setattr(client, "get_database", fake_get_db)
    cfg = MentorConfig(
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
        gemini_api_key="k",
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
    report = client.check_schema(cfg)
    assert report.ok is True
    assert report.topics_status_type == "select"


def test_renderer_outputs_blocks_and_markdown() -> None:
    score = ScoreBreakdown(
        daily_score=88,
        execution_pts=55,
        deep_hour_mastery_pts=20,
        retention_consistency_pts=13,
    )
    pace = PaceForecast(
        days_delta=2,
        status_label="Ahead",
        summary_text="2 days ahead of M1 pace",
        remaining_core_points=40,
        rolling_7d_velocity=5.5,
    )
    plan = MentorPlanResponse(
        tone_mode="Hype",
        selected_topics=[
            SelectedTopic(
                topic_id="t1",
                title="B-Tree Indexing",
                block_type="Deep hour",
                effort_points=3,
                reason="Core SQL foundation",
            )
        ],
        coaching_message="Strong momentum!",
    )
    cards = [FlashcardItem(id="c1", front="What is a clustered index?", back="...", box=1)]

    blocks = render_briefing_blocks(
        run_date=date(2026, 12, 23),
        mode_label="Normal",
        score=score,
        pace=pace,
        plan=plan,
        due_flashcards=cards,
    )
    md = render_briefing_markdown(
        run_date=date(2026, 12, 23),
        mode_label="Normal",
        score=score,
        pace=pace,
        plan=plan,
        due_flashcards=cards,
    )
    assert len(blocks) >= 5
    assert "B-Tree Indexing" in md
    assert "88/100" in md
