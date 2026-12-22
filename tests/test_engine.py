"""Unit tests for the deterministic Study Mentor Engine."""

from datetime import date, timedelta

from study_mentor.config import load_config
from study_mentor.engine import (
    build_candidate_pool,
    compute_daily_score,
    compute_pace_forecast,
    distribute_backlog,
    evaluate_yesterday_sprint,
    fallback_schedule,
    filter_due_flashcards,
    resolve_effective_mode,
)
from study_mentor.schemas import (
    DailyMentorLogItem,
    FlashcardItem,
    MentorMemoryState,
    ModuleItem,
    SprintSnapshot,
    SprintSnapshotTopic,
    TopicItem,
    WeeklyExamItem,
)


def _make_topic(
    idx: int,
    *,
    status: str = "Not started",
    mastery: str = "Not started",
    effort_points: int = 2,
    scheduled: date | None = None,
    times_rescheduled: int = 0,
    priority: str = "Core",
) -> TopicItem:
    return TopicItem(
        id=f"topic-{idx}",
        title=f"Topic {idx}",
        track="Algorithms",
        status=status,
        mastery=mastery,
        effort_points=effort_points,
        scheduled=scheduled,
        times_rescheduled=times_rescheduled,
        priority=priority,
        module_id="mod-1",
        order_index=idx,
    )


def test_heavy_backlog_capped_at_6_points_and_in_progress_prioritized() -> None:
    today = date(2026, 12, 23)
    overdue_topics = [
        _make_topic(i, scheduled=today - timedelta(days=5)) for i in range(1, 19)
    ]
    # Topics 19 and 20 are In progress
    overdue_topics.append(
        _make_topic(19, status="In progress", scheduled=today - timedelta(days=2))
    )
    overdue_topics.append(
        _make_topic(20, status="In progress", scheduled=today - timedelta(days=1))
    )

    candidates = build_candidate_pool(
        topics=overdue_topics, modules=[], exams=[], today=today, limit=15
    )
    pace = compute_pace_forecast(
        topics=overdue_topics,
        modules=[],
        recent_logs=[],
        recent_sessions=[],
        daily_point_cap=6,
        today=today,
        plan_end_date=date(2027, 12, 31),
    )
    plan = fallback_schedule(
        candidates=candidates,
        pace=pace,
        today=today,
        point_cap=6,
        mode_label="Normal",
    )

    total_pts = sum(t.effort_points for t in plan.selected_topics)
    assert total_pts <= 6
    selected_ids = {t.topic_id for t in plan.selected_topics}
    assert "topic-19" in selected_ids
    assert "topic-20" in selected_ids
    assert sum(1 for t in plan.selected_topics if t.block_type == "Deep hour") == 1

    # Remaining overdue topics should be smoothly distributed across future days <= 6 pts/day
    assert len(plan.reschedule_decisions) > 0
    by_day: dict[str, int] = {}
    topic_pts = {t.id: t.effort_points for t in overdue_topics}
    for res in plan.reschedule_decisions:
        assert date.fromisoformat(res.new_scheduled_date) > today
        by_day[res.new_scheduled_date] = (
            by_day.get(res.new_scheduled_date, 0) + topic_pts[res.topic_id]
        )
    assert all(pts <= 6 for pts in by_day.values())


def test_surge_day_gives_full_execution_and_tracks_bonus_points() -> None:
    today = date(2026, 12, 23)
    yesterday = today - timedelta(days=1)

    topics = [
        _make_topic(1, status="Done", mastery="Applied in lab", effort_points=3, scheduled=yesterday),
        _make_topic(2, status="Done", mastery="Explained from memory", effort_points=3, scheduled=yesterday),
        # Extra surge topics completed ahead of schedule
        _make_topic(3, status="Done", mastery="Seen", effort_points=2, scheduled=today),
        _make_topic(4, status="Done", mastery="Seen", effort_points=2, scheduled=today),
        _make_topic(5, status="Not started", effort_points=2, scheduled=today + timedelta(days=1)),
    ]
    memory = MentorMemoryState(
        current_streak=4,
        last_sprint_snapshot=SprintSnapshot(
            date=yesterday.isoformat(),
            mode="Normal",
            planned_points=6,
            topics=[
                SprintSnapshotTopic(id="topic-1", title="Topic 1", mastery="Not started", block_type="Deep hour", effort_points=3),
                SprintSnapshotTopic(id="topic-2", title="Topic 2", mastery="Seen", block_type="Supporting", effort_points=3),
            ],
        ),
    )

    planned, completed, bonus, deep_done, mastery_adv, missed = evaluate_yesterday_sprint(
        topics=topics, memory=memory, today=today
    )
    assert planned == 6
    assert completed == 6
    assert bonus == 4
    assert deep_done is True
    assert mastery_adv == 2
    assert missed == []

    score = compute_daily_score(
        planned_points=planned,
        completed_points=completed,
        bonus_points=bonus,
        deep_hour_completed=deep_done,
        mastery_advanced_count=mastery_adv,
        flashcards_reviewed_recently=True,
        current_streak=5,
        mode_label="Normal",
    )
    assert score.daily_score == 100
    assert score.execution_pts == 60
    assert score.bonus_points == 4


def test_stuck_topic_triggers_mentor_intervention() -> None:
    today = date(2026, 12, 23)
    topics = [
        _make_topic(1, times_rescheduled=3, scheduled=today - timedelta(days=4)),
        _make_topic(2, times_rescheduled=0, scheduled=today),
    ]
    pace = compute_pace_forecast(
        topics=topics,
        modules=[],
        recent_logs=[],
        recent_sessions=[],
        daily_point_cap=6,
        today=today,
        plan_end_date=date(2027, 12, 31),
    )
    plan = fallback_schedule(
        candidates=topics, pace=pace, today=today, point_cap=6, mode_label="Normal"
    )
    assert len(plan.interventions) == 1
    assert plan.interventions[0].topic_id == "topic-1"
    assert plan.interventions[0].times_rescheduled == 3
    assert "15" in plan.interventions[0].micro_task_15m


def test_leitner_flashcards_capped_at_15_and_saturday_exam_mode() -> None:
    saturday = date(2026, 12, 26)
    assert saturday.weekday() == 5
    exams = [WeeklyExamItem(id="ex-1", title="Week 4 Exam", status="Not started")]
    assert resolve_effective_mode("normal", saturday, exams) == "Exam Day"

    cards = [
        FlashcardItem(
            id=f"c-{i}",
            front=f"Card {i}",
            back="Answer",
            box=1,
            last_reviewed=None,
            topic_ids=["topic-1"],
        )
        for i in range(25)
    ]
    # Add a Box 3 card reviewed yesterday (not due yet: interval = 4 days)
    cards.append(
        FlashcardItem(
            id="c-not-due",
            front="Not due",
            back="Answer",
            box=3,
            last_reviewed=saturday - timedelta(days=1),
            topic_ids=["topic-1"],
        )
    )
    due = filter_due_flashcards(
        flashcards=cards, active_topic_ids={"topic-1"}, today=saturday, cap=15
    )
    assert len(due) == 15
    assert all(c.id != "c-not-due" for c in due)


def test_distribute_backlog_respects_daily_cap() -> None:
    today = date(2026, 12, 23)
    rem = [_make_topic(i, effort_points=3, scheduled=today) for i in range(1, 6)]
    decisions = distribute_backlog(
        remaining_candidates=rem, today=today, daily_point_cap=6
    )
    assert len(decisions) == 5
    assert decisions[0].new_scheduled_date == "2026-12-24"
    assert decisions[1].new_scheduled_date == "2026-12-24"
    assert decisions[2].new_scheduled_date == "2026-12-25"
    assert decisions[3].new_scheduled_date == "2026-12-25"
    assert decisions[4].new_scheduled_date == "2026-12-26"
