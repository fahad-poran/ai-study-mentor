"""Deterministic Study Mentor Engine: scoring, pace, backlog distribution, Leitner, fallback."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from study_mentor.config import MASTERY_RANK, MentorConfig
from study_mentor.schemas import (
    DailyMentorLogItem,
    FlashcardItem,
    MentorIntervention,
    MentorMemoryState,
    MentorPlanResponse,
    ModuleItem,
    PaceForecast,
    RecallQuestion,
    RescheduleDecision,
    ScoreBreakdown,
    SelectedTopic,
    SprintSnapshot,
    SprintSnapshotTopic,
    StudySessionItem,
    TopicItem,
    WeeklyExamItem,
)


def resolve_effective_mode(
    requested_mode: str, today: date, exams: list[WeeklyExamItem]
) -> Literal["Normal", "Minimum Day", "Bonus", "Exam Day"]:
    norm = requested_mode.strip().lower()
    if norm == "minimum_day":
        return "Minimum Day"
    if norm == "bonus":
        return "Bonus"
    # On Saturdays, prioritize Weekly Exam if an incomplete exam exists
    if today.weekday() == 5 and any(e.status.lower() != "done" for e in exams):
        return "Exam Day"
    return "Normal"


def resolve_point_cap(
    mode_label: str, config: MentorConfig, memory: MentorMemoryState
) -> int:
    base_cap = memory.daily_point_cap or config.daily_point_cap
    if mode_label == "Minimum Day":
        return config.minimum_day_points
    if mode_label == "Bonus":
        return config.bonus_extra_points
    if mode_label == "Exam Day":
        return max(2, base_cap - 2)  # Reserve energy for the Saturday Weekly Exam
    return base_cap


def evaluate_yesterday_sprint(
    *,
    topics: list[TopicItem],
    memory: MentorMemoryState,
    today: date,
) -> tuple[int, int, int, bool, int, list[TopicItem]]:
    """Compare yesterday's SprintSnapshot against current Notion state.

    Returns:
        (planned_points, completed_points, bonus_points,
         deep_hour_completed, mastery_advanced_count, missed_topics)
    """
    snapshot = memory.last_sprint_snapshot
    if not snapshot or snapshot.date == today.isoformat():
        return 0, 0, 0, False, 0, []

    topic_by_id = {t.id: t for t in topics}
    snap_ids = {st.id for st in snapshot.topics}
    planned_points = snapshot.planned_points or sum(
        st.effort_points for st in snapshot.topics
    )

    completed_points = 0
    deep_hour_completed = False
    mastery_advanced_count = 0
    missed_topics: list[TopicItem] = []

    for st in snapshot.topics:
        current = topic_by_id.get(st.id)
        if not current:
            continue
        prev_rank = MASTERY_RANK.get(st.mastery, 0)
        curr_rank = MASTERY_RANK.get(current.mastery, 0)
        advanced = curr_rank > prev_rank
        is_done = current.status.lower() == "done"

        if is_done or advanced:
            completed_points += st.effort_points
            if advanced:
                mastery_advanced_count += 1
            if st.block_type == "Deep hour":
                deep_hour_completed = True
        else:
            missed_topics.append(current)

    # Surge / extra work: Done topics scheduled for today or earlier not in snapshot
    # (only count topics scheduled recently so historical Done topics aren't double-counted)
    bonus_points = 0
    yesterday = today - timedelta(days=1)
    for t in topics:
        if t.id in snap_ids:
            continue
        if (
            t.status.lower() == "done"
            and t.scheduled is not None
            and yesterday <= t.scheduled <= today
        ):
            bonus_points += t.effort_points

    return (
        planned_points,
        completed_points,
        bonus_points,
        deep_hour_completed,
        mastery_advanced_count,
        missed_topics,
    )


def compute_daily_score(
    *,
    planned_points: int,
    completed_points: int,
    bonus_points: int,
    deep_hour_completed: bool,
    mastery_advanced_count: int,
    flashcards_reviewed_recently: bool,
    current_streak: int,
    mode_label: str,
) -> ScoreBreakdown:
    """Deterministic 0-100 Daily Score."""
    if planned_points <= 0:
        execution_pts = 60 if (completed_points + bonus_points) > 0 else 45
    else:
        ratio = min(1.0, completed_points / planned_points)
        execution_pts = int(round(ratio * 60))

    deep_pts = 0
    if deep_hour_completed:
        deep_pts += 10
    if mastery_advanced_count > 0:
        deep_pts += 10
    elif completed_points > 0 and mode_label == "Minimum Day":
        deep_pts += 10

    retention_pts = 0
    if flashcards_reviewed_recently:
        retention_pts += 10
    if current_streak > 0 or completed_points > 0 or mode_label == "Minimum Day":
        retention_pts += 10

    total = max(0, min(100, execution_pts + deep_pts + retention_pts))
    return ScoreBreakdown(
        daily_score=total,
        execution_pts=execution_pts,
        deep_hour_mastery_pts=deep_pts,
        retention_consistency_pts=retention_pts,
        planned_points=planned_points,
        completed_points=completed_points,
        bonus_points=bonus_points,
        deep_hour_completed=deep_hour_completed,
        mastery_advanced_count=mastery_advanced_count,
    )


def compute_pace_forecast(
    *,
    topics: list[TopicItem],
    modules: list[ModuleItem],
    recent_logs: list[DailyMentorLogItem],
    recent_sessions: list[StudySessionItem],
    daily_point_cap: int,
    today: date,
    plan_end_date: date,
) -> PaceForecast:
    """Calculate rolling 7-day velocity and days ahead/behind schedule."""
    if recent_logs:
        total_completed = sum(
            max(0, log.completed_points) for log in recent_logs[:7]
        )
        velocity = round(total_completed / max(1, len(recent_logs[:7])), 2)
    elif recent_sessions:
        total_mins = sum(max(0, s.duration_minutes) for s in recent_sessions)
        velocity = round((total_mins / 30.0) / 7.0, 2)  # ~30 min per effort point
    else:
        velocity = float(daily_point_cap)

    core_remaining = [
        t
        for t in topics
        if t.status.lower() != "done" and t.priority.lower() != "optional"
    ]
    remaining_core_points = sum(t.effort_points for t in core_remaining)

    # Identify active non-buffer module
    active_module: ModuleItem | None = None
    incomplete_module_ids = {t.module_id for t in core_remaining if t.module_id}
    ordered_modules = sorted(
        [m for m in modules if not m.is_buffer],
        key=lambda m: (m.start_date or date.max, m.title),
    )
    for mod in ordered_modules:
        if mod.id in incomplete_module_ids:
            active_module = mod
            break
    if active_module is None and ordered_modules:
        active_module = ordered_modules[0]

    # Compute schedule delta against active module (or overall plan)
    effective_daily_rate = max(1.0, velocity if velocity > 0 else float(daily_point_cap))
    if active_module and active_module.end_date:
        mod_remaining_pts = sum(
            t.effort_points
            for t in core_remaining
            if t.module_id == active_module.id
        )
        if mod_remaining_pts == 0:
            mod_remaining_pts = remaining_core_points
        days_left_in_mod = (active_module.end_date - today).days
        days_needed = int(round(mod_remaining_pts / float(daily_point_cap)))
        days_delta = days_left_in_mod - days_needed
        scope_label = active_module.title.split(":")[0].strip() or "current module"
    else:
        days_left = (plan_end_date - today).days
        days_needed = int(round(remaining_core_points / effective_daily_rate))
        days_delta = days_left - days_needed
        scope_label = "overall"

    if days_delta >= 2:
        status_label: Literal["Ahead", "On Pace", "Behind"] = "Ahead"
        summary = f"{days_delta} days ahead of {scope_label} pace"
    elif days_delta <= -2:
        status_label = "Behind"
        behind = abs(days_delta)
        extra_per_weekend = max(1, min(3, (behind + 2) // 3))
        summary = (
            f"{behind} days behind {scope_label} pace — "
            f"absorbable by adding {extra_per_weekend} pt on weekends"
        )
    else:
        status_label = "On Pace"
        summary = f"On pace with {scope_label} schedule"

    return PaceForecast(
        days_delta=days_delta,
        status_label=status_label,
        summary_text=summary,
        remaining_core_points=remaining_core_points,
        rolling_7d_velocity=velocity,
        active_module_name=active_module.title if active_module else "",
    )


def build_candidate_pool(
    *,
    topics: list[TopicItem],
    modules: list[ModuleItem],
    exams: list[WeeklyExamItem],
    today: date,
    limit: int = 15,
) -> list[TopicItem]:
    """Select an ordered, capped candidate pool respecting Module order and prerequisites."""
    module_rank = {
        m.id: idx
        for idx, m in enumerate(
            sorted(modules, key=lambda m: (m.start_date or date.max, m.title))
        )
    }

    # Collect weak topic keywords from recent Weekly Exams for re-entry
    weak_keywords: set[str] = set()
    for ex in exams:
        for wt in ex.weak_topics:
            if wt.strip():
                weak_keywords.add(wt.strip().lower())

    pending = [t for t in topics if t.status.lower() != "done"]

    def sort_key(t: TopicItem) -> tuple[int, int, int, int, date, int]:
        is_in_progress = 0 if t.status.lower() == "in progress" else 1
        is_weak_reentry = (
            0
            if any(
                kw in t.title.lower() or kw in t.track.lower()
                for kw in weak_keywords
            )
            else 1
        )
        is_overdue = (
            0 if (t.scheduled is not None and t.scheduled <= today) else 1
        )
        is_core = 0 if t.priority.lower() != "optional" else 1
        mod_idx = module_rank.get(t.module_id or "", 999)
        sched = t.scheduled or date.max
        return (is_in_progress, is_weak_reentry, is_overdue, is_core, sched, mod_idx * 1000 + t.order_index)

    ordered = sorted(pending, key=sort_key)
    return ordered[:limit]


def filter_due_flashcards(
    *,
    flashcards: list[FlashcardItem],
    active_topic_ids: set[str],
    today: date,
    cap: int = 15,
) -> list[FlashcardItem]:
    """Leitner Box due-card filter tied to today's active/recent topics, capped at 15."""
    due_cards: list[FlashcardItem] = []
    for card in flashcards:
        interval_days = 2 ** max(0, card.box - 1)
        is_due = (
            card.box == 1
            or card.last_reviewed is None
            or (today - card.last_reviewed).days >= interval_days
        )
        if not is_due:
            continue
        is_relevant = not active_topic_ids or any(
            tid in active_topic_ids for tid in card.topic_ids
        )
        if is_relevant:
            due_cards.append(card)

    # Sort Box 1 first, then oldest reviewed
    due_cards.sort(key=lambda c: (c.box, c.last_reviewed or date.min))
    return due_cards[:cap]


def distribute_backlog(
    *,
    remaining_candidates: list[TopicItem],
    today: date,
    daily_point_cap: int,
) -> list[RescheduleDecision]:
    """Smoothly spread deferred overdue/today topics across future days within daily_point_cap."""
    decisions: list[RescheduleDecision] = []
    day_offset = 1
    day_points = 0

    for topic in remaining_candidates:
        # Only explicitly reschedule topics that were scheduled today or earlier (overdue)
        if topic.scheduled is None or topic.scheduled > today:
            continue
        if day_points + topic.effort_points > daily_point_cap and day_points > 0:
            day_offset += 1
            day_points = 0
        target_date = today + timedelta(days=day_offset)
        day_points += topic.effort_points
        decisions.append(
            RescheduleDecision(
                topic_id=topic.id,
                new_scheduled_date=target_date.isoformat(),
                reason="Deferred smoothly to prevent daily overload",
            )
        )
    return decisions


def fallback_schedule(
    *,
    candidates: list[TopicItem],
    pace: PaceForecast,
    today: date,
    point_cap: int,
    mode_label: str,
) -> MentorPlanResponse:
    """Deterministic fallback scheduler when AI API fails or returns invalid JSON."""
    if pace.days_delta >= 2:
        tone: Literal["Hype", "Strategist", "Firm Accountability"] = "Hype"
    elif pace.days_delta <= -2:
        tone = "Firm Accountability"
    else:
        tone = "Strategist"

    selected: list[SelectedTopic] = []
    selected_ids: set[str] = set()
    used_points = 0
    deep_assigned = False

    for topic in candidates:
        if used_points + topic.effort_points > point_cap:
            continue
        if not deep_assigned and mode_label in ("Normal", "Bonus"):
            block: Literal["Deep hour", "Supporting"] = "Deep hour"
            deep_assigned = True
        else:
            block = "Supporting"
        selected.append(
            SelectedTopic(
                topic_id=topic.id,
                title=topic.title,
                block_type=block,
                effort_points=min(6, topic.effort_points),
                reason=(
                    "In progress priority"
                    if topic.status.lower() == "in progress"
                    else "Next foundational topic in queue"
                ),
            )
        )
        selected_ids.add(topic.id)
        used_points += topic.effort_points
        if used_points >= point_cap:
            break

    # Edge case: if smallest candidate exceeds point_cap (e.g. minimum day cap=2 and topic=3),
    # pick the first candidate capped at point_cap so the user still has 1 concrete task.
    if not selected and candidates:
        first = candidates[0]
        selected.append(
            SelectedTopic(
                topic_id=first.id,
                title=first.title,
                block_type="Deep hour" if mode_label in ("Normal", "Bonus") else "Supporting",
                effort_points=min(point_cap, first.effort_points),
                reason="Minimum-effort starter slice",
            )
        )
        selected_ids.add(first.id)

    remaining = [t for t in candidates if t.id not in selected_ids]
    reschedules = distribute_backlog(
        remaining_candidates=remaining,
        today=today,
        daily_point_cap=max(2, point_cap),
    )

    interventions = [
        MentorIntervention(
            topic_id=t.id,
            title=t.title,
            times_rescheduled=t.times_rescheduled,
            diagnosis="Rescheduled 3+ times — likely scope friction or missing prerequisite.",
            micro_task_15m=f"Spend 15 minutes reading the core overview of '{t.title}' and write 3 bullet takeaways.",
        )
        for t in candidates
        if t.times_rescheduled >= 3
    ]

    recall = [
        RecallQuestion(
            topic=s.title,
            question=f"Without notes, what problem does '{s.title}' solve and what is its main trade-off?",
            hint="Focus on time/space or consistency trade-offs.",
        )
        for s in selected[:2]
    ]

    coaching = (
        f"Deterministic fallback active ({pace.status_label}). "
        f"Focus on completing your {used_points}-point sprint cleanly without piling on backlog."
    )

    return MentorPlanResponse(
        tone_mode=tone,
        selected_topics=selected,
        reschedule_decisions=reschedules,
        interventions=interventions,
        coaching_message=coaching,
        active_recall_questions=recall,
    )


def build_sprint_snapshot(
    *,
    today: date,
    mode_label: str,
    plan: MentorPlanResponse,
    topics_by_id: dict[str, TopicItem],
) -> SprintSnapshot:
    snap_topics: list[SprintSnapshotTopic] = []
    for sel in plan.selected_topics:
        t = topics_by_id.get(sel.topic_id)
        snap_topics.append(
            SprintSnapshotTopic(
                id=sel.topic_id,
                title=sel.title,
                mastery=t.mastery if t else "Not started",
                block_type=sel.block_type,
                effort_points=sel.effort_points,
            )
        )
    return SprintSnapshot(
        date=today.isoformat(),
        mode=mode_label,
        planned_points=sum(s.effort_points for s in plan.selected_topics),
        topics=snap_topics,
    )
