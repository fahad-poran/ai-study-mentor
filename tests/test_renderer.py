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


def test_renderer_includes_clickable_links_and_left_over_section() -> None:
    from study_mentor.schemas import (
        MentorIntervention,
        ModuleItem,
        RecallQuestion,
        RescheduleDecision,
        TopicItem,
        WeeklyExamItem,
    )

    mod = ModuleItem(
        id="mod-1111-2222-3333-444455556666",
        title="Module 1: Databases",
        url="https://www.notion.so/Module-1-Databases-mod111122223333444455556666",
    )
    t_today = TopicItem(
        id="top-1111-2222-3333-444455556666",
        title="B-Tree Indexing",
        url="https://www.notion.so/B-Tree-Indexing-top111122223333444455556666",
        module_id=mod.id,
        source="https://use-the-index-luke.com/",
        done_when="Explain page splits from memory",
        effort_points=3,
    )
    t_missed = TopicItem(
        id="top-aaaa-bbbb-cccc-ddddeeeeffff",
        title="MVCC & Snapshots",
        url="https://www.notion.so/MVCC-Snapshots-topaaaabbbbccccddddeeeeffff",
        module_id=mod.id,
        status="In progress",
        mastery="Seen",
        effort_points=2,
        times_rescheduled=1,
    )
    t_deferred = TopicItem(
        id="12345678-9999-aaaa-bbbb-ccccddddeeee",
        title="Query Planner Costs",
        url="https://www.notion.so/Query-Planner-Costs-123456789999aaaabbbbccccddddeeee",
        module_id=mod.id,
        effort_points=2,
    )
    card = FlashcardItem(
        id="card-1111-2222-3333-444455556666",
        front="What is a clustered index?",
        back="...",
        url="https://www.notion.so/Clustered-Index-card111122223333444455556666",
        box=1,
    )
    exam = WeeklyExamItem(
        id="exam-1111-2222-3333-444455556666",
        title="Week 4 SQL Exam",
        url="https://www.notion.so/Week-4-SQL-Exam-exam111122223333444455556666",
        status="Not started",
    )

    score = ScoreBreakdown(
        daily_score=65,
        execution_pts=35,
        deep_hour_mastery_pts=20,
        retention_consistency_pts=10,
    )
    pace = PaceForecast(
        days_delta=-1,
        status_label="Behind",
        summary_text="1 day behind M1 pace",
        remaining_core_points=40,
        rolling_7d_velocity=4.0,
    )
    plan = MentorPlanResponse(
        tone_mode="Strategist",
        selected_topics=[
            SelectedTopic(
                topic_id=t_today.id,
                title=t_today.title,
                block_type="Deep hour",
                effort_points=3,
                reason="Core SQL foundation",
            )
        ],
        interventions=[
            MentorIntervention(
                topic_id=t_deferred.id,
                title=t_deferred.title,
                times_rescheduled=3,
                diagnosis="Too broad",
                micro_task_15m="Read EXPLAIN basics",
            )
        ],
        reschedule_decisions=[
            RescheduleDecision(
                topic_id=t_deferred.id,
                new_scheduled_date="2026-12-27",
                reason="Smoothed to avoid overload",
            )
        ],
        coaching_message="Focus cleanly today.",
        active_recall_questions=[
            RecallQuestion(
                topic="B-Tree Indexing",
                question="Why is height O(log n)?",
                hint="Fan-out factor",
            )
        ],
    )

    topics_by_id = {t.id: t for t in (t_today, t_missed, t_deferred)}
    modules_by_id = {mod.id: mod}

    blocks = render_briefing_blocks(
        run_date=date(2026, 12, 26),
        mode_label="Exam Day",
        score=score,
        pace=pace,
        plan=plan,
        due_flashcards=[card],
        exam_today=exam,
        topics_by_id=topics_by_id,
        modules_by_id=modules_by_id,
        missed_topics=[t_missed],
    )
    md = render_briefing_markdown(
        run_date=date(2026, 12, 26),
        mode_label="Exam Day",
        score=score,
        pace=pace,
        plan=plan,
        due_flashcards=[card],
        exam_today=exam,
        topics_by_id=topics_by_id,
        modules_by_id=modules_by_id,
        missed_topics=[t_missed],
    )

    # Collect every clickable link URL emitted across Notion blocks
    found_urls: set[str] = set()
    for block in blocks:
        btype = block["type"]
        for rt in block.get(btype, {}).get("rich_text", []):
            link = rt.get("text", {}).get("link")
            if link and link.get("url"):
                found_urls.add(link["url"])

    assert t_today.url in found_urls
    assert t_missed.url in found_urls
    assert t_deferred.url in found_urls
    assert mod.url in found_urls
    assert card.url in found_urls
    assert exam.url in found_urls
    assert t_today.source in found_urls

    # Deferred backlog must show human title, not truncated UUID prefix
    assert "12345678…" not in md
    assert f"[{t_deferred.title}]({t_deferred.url})" in md
    assert "## Left Over From Yesterday (Missed Topics)" in md
    assert f"[{t_missed.title}]({t_missed.url})" in md
    assert f"[{mod.title}]({mod.url})" in md
    assert f"[Source]({t_today.source})" in md
    assert f"[{card.front}]({card.url})" in md
    assert f"[{exam.title}]({exam.url})" in md
    assert "Rescheduled: 1x" in md

    # Missed topics section must link to the topic itself, not append the parent Module link
    missed_section = md.split("## Left Over From Yesterday (Missed Topics)")[1].split("## ")[0]
    assert f"[{t_missed.title}]({t_missed.url})" in missed_section
    assert mod.url not in missed_section
    assert "Chapter:" not in missed_section

    # Today's Sprint still includes the parent Module link
    sprint_section = md.split("## Today's Sprint (Chapters & Topics to Read)")[1].split("## ")[0]
    assert f"[{mod.title}]({mod.url})" in sprint_section
