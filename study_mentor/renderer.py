"""Render Daily Mentor Briefing as Notion blocks and stdout Markdown."""

from __future__ import annotations

from datetime import date
from typing import Any

from study_mentor.schemas import (
    FlashcardItem,
    MentorPlanResponse,
    PaceForecast,
    ScoreBreakdown,
    WeeklyExamItem,
)


def _rich_text(
    content: str, *, bold: bool = False, italic: bool = False, color: str = "default"
) -> dict[str, Any]:
    return {
        "type": "text",
        "text": {"content": content[:2000]},
        "annotations": {
            "bold": bold,
            "italic": italic,
            "strikethrough": False,
            "underline": False,
            "code": False,
            "color": color,
        },
    }


def _heading_2(text: str) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "heading_2",
        "heading_2": {"rich_text": [_rich_text(text)]},
    }


def _paragraph(text: str, *, bold_prefix: str = "") -> dict[str, Any]:
    parts = []
    if bold_prefix:
        parts.append(_rich_text(bold_prefix, bold=True))
    parts.append(_rich_text(text))
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {"rich_text": parts},
    }


def _bullet(text: str, *, bold_prefix: str = "") -> dict[str, Any]:
    parts = []
    if bold_prefix:
        parts.append(_rich_text(bold_prefix, bold=True))
    parts.append(_rich_text(text))
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": parts},
    }


def _callout(emoji: str, text: str, color: str = "blue_background") -> dict[str, Any]:
    return {
        "object": "block",
        "type": "callout",
        "callout": {
            "icon": {"type": "emoji", "emoji": emoji},
            "color": color,
            "rich_text": [_rich_text(text)],
        },
    }


def render_briefing_blocks(
    *,
    run_date: date,
    mode_label: str,
    score: ScoreBreakdown,
    pace: PaceForecast,
    plan: MentorPlanResponse,
    due_flashcards: list[FlashcardItem],
    exam_today: WeeklyExamItem | None = None,
) -> list[dict[str, Any]]:
    """Build compact Notion blocks for the Daily Mentor Logs page body."""
    blocks: list[dict[str, Any]] = [
        _callout(
            "🧠",
            f"Daily Score: {score.daily_score}/100 | Mode: {mode_label} | Tone: {plan.tone_mode}\n"
            f"Pace Forecast: {pace.summary_text} (7d velocity: {pace.rolling_7d_velocity} pts/day)",
            color="yellow_background" if pace.status_label == "Behind" else "blue_background",
        ),
        _heading_2("1. Diagnosis & Coaching"),
        _paragraph(plan.coaching_message),
        _paragraph(
            f"Execution {score.execution_pts}/60 | Deep Hour & Mastery {score.deep_hour_mastery_pts}/20 | "
            f"Retention & Consistency {score.retention_consistency_pts}/20 | Bonus +{score.bonus_points} pts",
            bold_prefix="Yesterday Breakdown: ",
        ),
    ]

    if exam_today:
        blocks.append(_heading_2("Saturday Weekly Exam Priority"))
        blocks.append(
            _callout(
                "📝",
                f"Exam: {exam_today.title} (Status: {exam_today.status}) — 10 questions + 2 written answers.",
                color="purple_background",
            )
        )

    blocks.append(_heading_2("2. Today's Sprint Plan"))
    for item in plan.selected_topics:
        tag = "🔥 Deep hour" if item.block_type == "Deep hour" else "Supporting"
        blocks.append(
            _bullet(
                f"{item.title} ({item.effort_points} pts) — {item.reason}",
                bold_prefix=f"[{tag}] ",
            )
        )

    if plan.interventions:
        blocks.append(_heading_2("3. Stuck-Topic Interventions (3+ Reschedules)"))
        for iv in plan.interventions:
            blocks.append(
                _bullet(
                    f"{iv.title} (rescheduled {iv.times_rescheduled}x): {iv.diagnosis} → 15m Micro-task: {iv.micro_task_15m}",
                    bold_prefix="⚠️ ",
                )
            )

    if plan.reschedule_decisions:
        blocks.append(_heading_2("4. Backlog Smoothly Deferred"))
        for res in plan.reschedule_decisions[:10]:
            blocks.append(
                _bullet(f"Moved to {res.new_scheduled_date} — {res.reason}", bold_prefix=f"{res.topic_id[:8]}…: ")
            )

    blocks.append(_heading_2(f"5. Filtered Flashcard Queue ({len(due_flashcards)} due)"))
    if due_flashcards:
        for card in due_flashcards:
            blocks.append(_bullet(f"{card.front} (Box {card.box})"))
    else:
        blocks.append(_paragraph("No due flashcards for today's active topics."))

    blocks.append(_heading_2("6. Minimum Day Fallback"))
    blocks.append(
        _paragraph(
            "If energy drops today, complete just 25 minutes on your Deep hour starter task + 5 Box-1 flashcards to protect your streak."
        )
    )

    if plan.active_recall_questions:
        blocks.append(_heading_2("7. Active Recall Check"))
        for q in plan.active_recall_questions:
            blocks.append(
                _bullet(f"{q.question} (Hint: {q.hint})", bold_prefix=f"[{q.topic}] ")
            )

    return blocks


def render_briefing_markdown(
    *,
    run_date: date,
    mode_label: str,
    score: ScoreBreakdown,
    pace: PaceForecast,
    plan: MentorPlanResponse,
    due_flashcards: list[FlashcardItem],
    exam_today: WeeklyExamItem | None = None,
) -> str:
    """Render readable Markdown briefing for --dry-run stdout."""
    lines: list[str] = [
        f"# CS Mastery HQ — Daily Mentor Briefing ({run_date.isoformat()})",
        f"- **Mode:** {mode_label} | **Tone:** {plan.tone_mode}",
        f"- **Daily Score:** {score.daily_score}/100 (Exec {score.execution_pts}/60, Deep/Mastery {score.deep_hour_mastery_pts}/20, Retention {score.retention_consistency_pts}/20, Bonus +{score.bonus_points})",
        f"- **Pace Forecast:** {pace.summary_text} (7d velocity: {pace.rolling_7d_velocity} pts/day, Remaining Core: {pace.remaining_core_points} pts)",
        "",
        "## Mentor Note",
        plan.coaching_message,
        "",
    ]
    if exam_today:
        lines.extend([
            "## Saturday Weekly Exam",
            f"- **{exam_today.title}** (Status: {exam_today.status})",
            "",
        ])

    lines.append("## Today's Sprint")
    for item in plan.selected_topics:
        lines.append(
            f"- **[{item.block_type}]** {item.title} ({item.effort_points} pts) — {item.reason}"
        )
    lines.append("")

    if plan.interventions:
        lines.append("## Stuck-Topic Interventions")
        for iv in plan.interventions:
            lines.append(
                f"- **{iv.title}** ({iv.times_rescheduled}x): {iv.diagnosis} | 15m Micro-task: {iv.micro_task_15m}"
            )
        lines.append("")

    lines.append(f"## Filtered Flashcards ({len(due_flashcards)} due)")
    for card in due_flashcards:
        lines.append(f"- [Box {card.box}] {card.front}")
    if not due_flashcards:
        lines.append("- None due today.")
    lines.append("")

    if plan.active_recall_questions:
        lines.append("## Active Recall Check")
        for q in plan.active_recall_questions:
            lines.append(f"- **[{q.topic}]** {q.question} *(Hint: {q.hint})*")

    return "\n".join(lines)
