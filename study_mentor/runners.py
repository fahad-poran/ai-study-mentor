"""Orchestration runners for check-schema, run-daily, and run-weekly."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from typing import Any

from study_mentor.ai_client import AIClient, AIValidationError
from study_mentor.config import MentorConfig
from study_mentor.engine import (
    build_candidate_pool,
    build_sprint_snapshot,
    compute_daily_score,
    compute_pace_forecast,
    evaluate_yesterday_sprint,
    fallback_schedule,
    filter_due_flashcards,
    resolve_effective_mode,
    resolve_point_cap,
)
from study_mentor.exam_grader import compute_exam_score, select_exams_to_grade
from study_mentor.notion_client import NotionClient, extract_blocks_text
from study_mentor.notifier import format_morning_message, send_notifications
from study_mentor.renderer import (
    render_briefing_blocks,
    render_briefing_markdown,
    render_exam_grading_blocks,
    render_exam_grading_markdown,
)
from study_mentor.schemas import (
    DailyMentorLogItem,
    ScoreBreakdown,
    SprintSnapshot,
    WeeklyRollupResponse,
)


def run_check_schema(config: MentorConfig, notion: NotionClient) -> int:
    """Validate Notion token, database IDs, and required/optional properties."""
    report = notion.check_schema(config)
    print(f"Notion API Version: {notion.api_version}")
    print(f"Detected Topics.Status property type: {report.topics_status_type}")
    print("-" * 60)
    for db in report.databases:
        status_str = "OK" if db.ok else "FAIL"
        print(f"[{status_str}] {db.name} ({db.db_id or 'MISSING ID'})")
        if db.error:
            print(f"   Error: {db.error}")
        if db.missing_required:
            print(f"   Missing REQUIRED properties: {', '.join(db.missing_required)}")
        if db.missing_optional:
            print(
                f"   Missing optional properties (defaults used): {', '.join(db.missing_optional)}"
            )
    print("-" * 60)
    if report.ok:
        print("Schema check PASSED.")
        return 0
    print("Schema check FAILED. Fix missing required databases/properties above.", file=sys.stderr)
    return 1


def run_daily(
    config: MentorConfig,
    notion: NotionClient,
    ai_client: AIClient,
    *,
    mode: str = "normal",
    dry_run: bool = False,
) -> int:
    """Execute the Daily AI Study Mentor pipeline."""
    today = datetime.now(config.tz).date()
    seven_days_ago = today - timedelta(days=7)

    # Populate schema metadata (auto-detects Topics.Status type & optional props)
    schema_report = notion.check_schema(config)
    if not schema_report.ok:
        print(
            "[Warning] Some required Notion schema fields are missing; proceeding carefully.",
            file=sys.stderr,
        )

    topics = notion.fetch_topics(config.topics_db_id)
    modules = notion.fetch_modules(config.modules_db_id)
    sessions = notion.fetch_recent_sessions(config.sessions_db_id, seven_days_ago)
    flashcards = notion.fetch_flashcards(config.flashcards_db_id)
    exams = notion.fetch_weekly_exams(config.exams_db_id)
    recent_logs = notion.fetch_recent_mentor_logs(
        config.mentor_logs_db_id, seven_days_ago
    )
    memory = notion.fetch_mentor_memory(config.mentor_memory_db_id)
    existing_today_log = notion.find_mentor_log_for_date(
        config.mentor_logs_db_id, today
    )

    mode_label = resolve_effective_mode(mode, today, exams)
    point_cap = resolve_point_cap(mode_label, config, memory)
    is_bonus_rerun = mode_label == "Bonus"
    is_same_day_rerun = existing_today_log is not None

    # 1. Evaluate yesterday's sprint (skip re-scoring & rescheduling on bonus/same-day reruns)
    if is_bonus_rerun and existing_today_log is not None:
        score = ScoreBreakdown(
            daily_score=existing_today_log.daily_score,
            execution_pts=min(60, existing_today_log.daily_score),
            deep_hour_mastery_pts=0,
            retention_consistency_pts=max(0, existing_today_log.daily_score - 60),
            planned_points=existing_today_log.planned_points,
            completed_points=existing_today_log.completed_points,
        )
        missed_topics = []
        new_streak = memory.current_streak
    else:
        (
            planned_pts,
            completed_pts,
            bonus_pts,
            deep_done,
            mastery_adv,
            missed_topics,
        ) = evaluate_yesterday_sprint(topics=topics, memory=memory, today=today)

        flashcards_recent = any(
            c.last_reviewed is not None and (today - c.last_reviewed).days <= 1
            for c in flashcards
        )
        if not is_same_day_rerun:
            if completed_pts > 0 or bonus_pts > 0 or mode_label == "Minimum Day":
                new_streak = memory.current_streak + 1
            else:
                new_streak = 0 if planned_pts > 0 else memory.current_streak
        else:
            new_streak = memory.current_streak

        score = compute_daily_score(
            planned_points=planned_pts,
            completed_points=completed_pts,
            bonus_points=bonus_pts,
            deep_hour_completed=deep_done,
            mastery_advanced_count=mastery_adv,
            flashcards_reviewed_recently=flashcards_recent,
            current_streak=new_streak,
            mode_label=mode_label,
        )

    # 2. Pace Forecast
    pace = compute_pace_forecast(
        topics=topics,
        modules=modules,
        recent_logs=recent_logs,
        recent_sessions=sessions,
        daily_point_cap=memory.daily_point_cap or config.daily_point_cap,
        today=today,
        plan_end_date=memory.target_end_date or config.plan_end_date,
    )

    # 3. Candidate pool (exclude already-assigned today's tasks when in Bonus mode)
    already_assigned_today: set[str] = set()
    if (
        is_bonus_rerun
        and memory.last_sprint_snapshot
        and memory.last_sprint_snapshot.date == today.isoformat()
    ):
        already_assigned_today = {
            t.id for t in memory.last_sprint_snapshot.topics
        }

    filtered_topics = [t for t in topics if t.id not in already_assigned_today]
    candidates = build_candidate_pool(
        topics=filtered_topics,
        modules=modules,
        exams=exams,
        today=today,
        limit=15,
    )
    candidate_ids = {t.id for t in candidates}

    # 4. Compact AI payload + LLM call with deterministic fallback
    stuck_topics = [
        {
            "topic_id": t.id,
            "title": t.title,
            "times_rescheduled": t.times_rescheduled,
            "blocker_note": t.blocker_note,
        }
        for t in candidates
        if t.times_rescheduled >= 3
    ]
    recent_blockers = [
        {"title": t.title, "note": t.blocker_note}
        for t in topics
        if t.blocker_note
    ][:10]

    ai_payload: dict[str, Any] = {
        "today": today.isoformat(),
        "mode": mode_label,
        "daily_point_cap": point_cap,
        "metrics": {
            "daily_score": score.daily_score,
            "streak": new_streak,
            "days_delta": pace.days_delta,
            "pace_summary": pace.summary_text,
            "rolling_7d_velocity": pace.rolling_7d_velocity,
        },
        "weekly_student_profile": memory.weekly_student_profile,
        "stuck_topics": stuck_topics,
        "recent_blockers": recent_blockers,
        "candidates": [
            {
                "topic_id": t.id,
                "title": t.title,
                "track": t.track,
                "status": t.status,
                "mastery": t.mastery,
                "effort_points": t.effort_points,
                "priority": t.priority,
                "scheduled": t.scheduled.isoformat() if t.scheduled else None,
                "times_rescheduled": t.times_rescheduled,
            }
            for t in candidates
        ],
    }

    try:
        plan = ai_client.generate_daily_plan(
            payload=ai_payload,
            candidate_ids=candidate_ids,
            point_cap=point_cap,
            today=today,
            mode=mode.lower(),
        )
    except AIValidationError as err:
        print(
            f"[Fallback] AI Mentor unavailable or invalid ({err}); using deterministic scheduler.",
            file=sys.stderr,
        )
        plan = fallback_schedule(
            candidates=candidates,
            pace=pace,
            today=today,
            point_cap=point_cap,
            mode_label=mode_label,
        )

    # 5. Leitner Flashcard Queue + Saturday Exam check
    active_ids = {s.topic_id for s in plan.selected_topics}
    due_cards = filter_due_flashcards(
        flashcards=flashcards,
        active_topic_ids=active_ids,
        today=today,
        cap=config.flashcard_cap,
    )
    exam_today = None
    if mode_label == "Exam Day":
        exam_today = next(
            (e for e in exams if e.status.lower() != "done"), None
        )

    topics_by_id = {t.id: t for t in topics}
    modules_by_id = {m.id: m for m in modules}

    blocks = render_briefing_blocks(
        run_date=today,
        mode_label=mode_label,
        score=score,
        pace=pace,
        plan=plan,
        due_flashcards=due_cards,
        exam_today=exam_today,
        topics_by_id=topics_by_id,
        modules_by_id=modules_by_id,
        missed_topics=missed_topics,
    )
    md_output = render_briefing_markdown(
        run_date=today,
        mode_label=mode_label,
        score=score,
        pace=pace,
        plan=plan,
        due_flashcards=due_cards,
        exam_today=exam_today,
        topics_by_id=topics_by_id,
        modules_by_id=modules_by_id,
        missed_topics=missed_topics,
    )

    if dry_run:
        print("=== AI MENTOR PLAN (JSON) ===")
        print(plan.model_dump_json(indent=2))
        print("\n=== RENDERED BRIEFING (MARKDOWN) ===")
        print(md_output)
        print("\n[Dry Run] Skipped all Notion mutations and notifications.")
        return 0

    # 6. Persist mutations to Notion
    for sel in plan.selected_topics:
        notion.update_topic_schedule(
            sel.topic_id,
            scheduled_date=today,
            block_type=sel.block_type,
        )
    for res in plan.reschedule_decisions:
        notion.update_topic_schedule(
            res.topic_id,
            scheduled_date=datetime.strptime(res.new_scheduled_date, "%Y-%m-%d").date(),
        )
    if not is_bonus_rerun and not is_same_day_rerun:
        for missed in missed_topics:
            notion.update_topic_schedule(
                missed.id,
                times_rescheduled=missed.times_rescheduled + 1,
            )

    new_snapshot = build_sprint_snapshot(
        today=today,
        mode_label=mode_label,
        plan=plan,
        topics_by_id=topics_by_id,
    )
    if (
        is_bonus_rerun
        and memory.last_sprint_snapshot
        and memory.last_sprint_snapshot.date == today.isoformat()
    ):
        merged_topics = memory.last_sprint_snapshot.topics + new_snapshot.topics
        new_snapshot = SprintSnapshot(
            date=today.isoformat(),
            mode="Bonus",
            planned_points=sum(t.effort_points for t in merged_topics),
            topics=merged_topics,
        )

    log_title = f"{today.isoformat()} — Score {score.daily_score} [{mode_label}]"
    log_id = notion.upsert_daily_mentor_log(
        config.mentor_logs_db_id,
        existing_log_id=existing_today_log.id if existing_today_log else None,
        title=log_title,
        log_date=today,
        daily_score=score.daily_score,
        planned_points=new_snapshot.planned_points,
        completed_points=score.completed_points,
        mode=mode_label,
        pace_forecast=pace.summary_text,
        tone_mode=plan.tone_mode,
        blocks=blocks,
    )
    notion.save_mentor_memory(
        config.mentor_memory_db_id,
        memory,
        current_streak=new_streak,
        snapshot=new_snapshot,
    )

    msg = format_morning_message(
        run_date=today,
        mode_label=mode_label,
        score=score,
        pace=pace,
        plan=plan,
        notion_log_id=log_id,
    )
    send_notifications(config, message=msg)
    print(f"[Done] Published Daily Mentor Briefing ({log_title}) -> {log_id}")
    return 0


def run_weekly(
    config: MentorConfig,
    notion: NotionClient,
    ai_client: AIClient,
    *,
    dry_run: bool = False,
) -> int:
    """Execute Sunday night Weekly Memory Rollup (<200 words written to Mentor Memory)."""
    today = datetime.now(config.tz).date()
    seven_days_ago = today - timedelta(days=7)

    notion.check_schema(config)
    logs = notion.fetch_recent_mentor_logs(config.mentor_logs_db_id, seven_days_ago)
    sessions = notion.fetch_recent_sessions(config.sessions_db_id, seven_days_ago)
    exams = notion.fetch_weekly_exams(config.exams_db_id)
    memory = notion.fetch_mentor_memory(config.mentor_memory_db_id)

    payload = {
        "week_ending": today.isoformat(),
        "previous_profile": memory.weekly_student_profile,
        "daily_logs": [
            {
                "date": l.log_date.isoformat() if l.log_date else "",
                "score": l.daily_score,
                "planned": l.planned_points,
                "completed": l.completed_points,
                "mode": l.mode,
            }
            for l in logs
        ],
        "study_sessions": [
            {
                "date": s.session_date.isoformat() if s.session_date else "",
                "block": s.block_type,
                "minutes": s.duration_minutes,
                "notes": s.notes,
            }
            for s in sessions
        ],
        "recent_exams": [
            {
                "title": e.title,
                "status": e.status,
                "score": e.score,
                "result": e.result,
                "weak_topics": e.weak_topics,
            }
            for e in exams[:4]
        ],
    }

    try:
        rollup = ai_client.generate_weekly_rollup(payload)
    except AIValidationError as err:
        print(
            f"[Fallback] Weekly AI rollup failed ({err}); using deterministic summary.",
            file=sys.stderr,
        )
        avg_score = (
            round(sum(l.daily_score for l in logs) / len(logs)) if logs else 0
        )
        weak = [wt for e in exams[:2] for wt in e.weak_topics][:5]
        rollup = WeeklyRollupResponse(
            weekly_profile_summary=(
                f"Week ending {today.isoformat()}: Logged {len(logs)} mentor days "
                f"(avg score {avg_score}/100) and {len(sessions)} study sessions. "
                f"Weak areas flagged: {', '.join(weak) if weak else 'None logged'}."
            ),
            weak_tracks=weak,
            best_study_days=[],
            recurring_blockers=[],
        )

    if dry_run:
        print("=== WEEKLY ROLLUP (JSON) ===")
        print(rollup.model_dump_json(indent=2))
        print("\n[Dry Run] Skipped Notion Mentor Memory update.")
        return 0

    notion.save_mentor_memory(
        config.mentor_memory_db_id,
        memory,
        weekly_profile=rollup.weekly_profile_summary,
        last_weekly_rollup=today,
    )
    print(f"[Done] Updated Mentor Memory Weekly Student Profile ({today.isoformat()}).")
    return 0


def run_grade_exams(
    config: MentorConfig,
    notion: NotionClient,
    ai_client: AIClient,
    *,
    exam_id: str = "",
    include_all: bool = False,
    dry_run: bool = False,
) -> int:
    """Read Weekly Exams pages, grade answers with AI, and append AI Grading Report."""
    today = datetime.now(config.tz).date()
    exams = notion.fetch_weekly_exams(config.exams_db_id)
    targets = select_exams_to_grade(
        exams, exam_id=exam_id, include_all=include_all
    )
    if not targets:
        print("No matching exams to grade (use --all or --exam-id to re-grade).")
        return 0

    graded_count = 0
    for exam in targets:
        blocks = notion.fetch_page_blocks(exam.id)
        page_text = extract_blocks_text(blocks, stop_at_heading="AI Grading Report")
        if not page_text.strip():
            print(f"[Skip] Exam '{exam.title}' ({exam.id}) has no content.")
            continue

        grading = ai_client.grade_exam_page(
            exam_title=exam.title,
            page_text=page_text,
        )
        summary = compute_exam_score(grading, count_unanswered_as_wrong=False)

        if dry_run:
            md = render_exam_grading_markdown(
                exam_title=exam.title,
                grading=grading,
                summary=summary,
                run_date=today,
            )
            print(md)
            print("\n[Dry Run] Skipped Notion exam page and database updates.\n")
        else:
            report_blocks = render_exam_grading_blocks(
                exam_title=exam.title,
                grading=grading,
                summary=summary,
                run_date=today,
            )
            notion.replace_or_append_grading_section(
                exam.id, report_blocks, marker_heading="AI Grading Report"
            )
            notion.update_weekly_exam_grade(
                config.exams_db_id,
                exam.id,
                score=summary.score_percent,
                result=summary.result,
                weak_topics=grading.weak_topics,
            )
            print(
                f"[Done] Graded '{exam.title}' -> {summary.score_percent}/100 ({summary.result}) "
                f"[R:{summary.right_count} P:{summary.partial_count} W:{summary.wrong_count} U:{summary.unanswered_count}]"
            )
        graded_count += 1

    if graded_count == 0:
        print("No non-empty exam pages were graded.")
    return 0

