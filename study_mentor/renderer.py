"""Render Daily Mentor Briefing as Notion blocks and stdout Markdown."""

from __future__ import annotations

from datetime import date
from typing import Any

from study_mentor.schemas import (
    ExamGradingResponse,
    ExamScoreSummary,
    FlashcardItem,
    MentorPlanResponse,
    ModuleItem,
    PaceForecast,
    ScoreBreakdown,
    TopicItem,
    WeeklyExamItem,
)


def _notion_page_url(page_id: str, explicit_url: str = "") -> str:
    if explicit_url:
        return explicit_url
    clean_id = page_id.replace("-", "").strip()
    return f"https://www.notion.so/{clean_id}" if clean_id else ""


def _md_link(label: str, url: str) -> str:
    return f"[{label}]({url})" if url else label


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


def _link_text(
    content: str,
    url: str,
    *,
    bold: bool = False,
    italic: bool = False,
    color: str = "default",
) -> dict[str, Any]:
    text_obj: dict[str, Any] = {"content": content[:2000]}
    if url:
        text_obj["link"] = {"url": url}
    return {
        "type": "text",
        "text": text_obj,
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
    return _bullet_parts(parts)


def _bullet_parts(parts: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": parts},
    }


def _callout(emoji: str, text: str, color: str = "blue_background") -> dict[str, Any]:
    return _callout_parts(emoji, [_rich_text(text)], color=color)


def _callout_parts(
    emoji: str, parts: list[dict[str, Any]], color: str = "blue_background"
) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "callout",
        "callout": {
            "icon": {"type": "emoji", "emoji": emoji},
            "color": color,
            "rich_text": parts,
        },
    }


def _find_topic_by_title(
    title: str, topics_by_id: dict[str, TopicItem]
) -> TopicItem | None:
    target = title.strip().lower()
    if not target:
        return None
    for topic in topics_by_id.values():
        if topic.title.strip().lower() == target:
            return topic
    return None


def _topic_meta_parts(
    topic: TopicItem | None,
    modules_by_id: dict[str, ModuleItem],
    *,
    include_module: bool = True,
) -> list[dict[str, Any]]:
    """Return Notion rich_text fragments for a topic's optional parent Chapter/Module and Source URL."""
    parts: list[dict[str, Any]] = []
    if not topic:
        return parts

    if include_module:
        module = modules_by_id.get(topic.module_id or "") if topic.module_id else None
        if module:
            mod_url = _notion_page_url(module.id, module.url)
            parts.append(_rich_text(" · Chapter: ", color="gray"))
            parts.append(_link_text(module.title, mod_url, color="gray"))

    source = (topic.source or "").strip()
    if source.startswith(("http://", "https://")):
        parts.append(_rich_text(" · "))
        parts.append(_link_text("Source", source, italic=True))
    return parts


def _topic_meta_md(
    topic: TopicItem | None,
    modules_by_id: dict[str, ModuleItem],
    *,
    include_module: bool = True,
) -> str:
    """Return Markdown fragments for a topic's optional parent Chapter/Module and Source URL."""
    if not topic:
        return ""
    bits: list[str] = []
    if include_module:
        module = modules_by_id.get(topic.module_id or "") if topic.module_id else None
        if module:
            bits.append(f"Chapter: {_md_link(module.title, _notion_page_url(module.id, module.url))}")
    source = (topic.source or "").strip()
    if source.startswith(("http://", "https://")):
        bits.append(_md_link("Source", source))
    return (" · " + " · ".join(bits)) if bits else ""


def render_briefing_blocks(
    *,
    run_date: date,
    mode_label: str,
    score: ScoreBreakdown,
    pace: PaceForecast,
    plan: MentorPlanResponse,
    due_flashcards: list[FlashcardItem],
    exam_today: WeeklyExamItem | None = None,
    topics_by_id: dict[str, TopicItem] | None = None,
    modules_by_id: dict[str, ModuleItem] | None = None,
    missed_topics: list[TopicItem] | None = None,
) -> list[dict[str, Any]]:
    """Build compact Notion blocks for the Daily Mentor Logs page body with clickable links."""
    t_map = topics_by_id or {}
    m_map = modules_by_id or {}
    left_over = missed_topics or []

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
        exam_url = _notion_page_url(exam_today.id, exam_today.url)
        blocks.append(_heading_2("Saturday Weekly Exam Priority"))
        blocks.append(
            _callout_parts(
                "📝",
                [
                    _rich_text("Exam: ", bold=True),
                    _link_text(exam_today.title, exam_url, bold=True),
                    _rich_text(
                        f" (Status: {exam_today.status}) — 10 questions + 2 written answers."
                    ),
                ],
                color="purple_background",
            )
        )

    blocks.append(_heading_2("2. Today's Sprint Plan (Chapters & Topics to Read)"))
    for item in plan.selected_topics:
        tag = "🔥 Deep hour" if item.block_type == "Deep hour" else "Supporting"
        topic = t_map.get(item.topic_id)
        topic_url = _notion_page_url(item.topic_id, topic.url if topic else "")
        parts: list[dict[str, Any]] = [
            _rich_text(f"[{tag}] ", bold=True),
            _link_text(item.title, topic_url, bold=True),
            _rich_text(f" ({item.effort_points} pts) — {item.reason}"),
        ]
        parts.extend(_topic_meta_parts(topic, m_map))
        if topic and topic.done_when.strip():
            parts.append(_rich_text(f" | Done when: {topic.done_when.strip()}", italic=True))
        blocks.append(_bullet_parts(parts))

    blocks.append(_heading_2("3. Left Over From Yesterday (Missed Topics)"))
    if left_over:
        for missed in left_over:
            missed_url = _notion_page_url(missed.id, missed.url)
            parts = [
                _rich_text("⚠️ "),
                _link_text(missed.title, missed_url, bold=True),
                _rich_text(
                    f" ({missed.effort_points} pts) — Status: {missed.status} | Mastery: {missed.mastery} | Rescheduled: {missed.times_rescheduled}x"
                ),
            ]
            parts.extend(_topic_meta_parts(missed, m_map, include_module=False))
            blocks.append(_bullet_parts(parts))
    else:
        blocks.append(_paragraph("No missed topics from yesterday's sprint."))

    if plan.interventions:
        blocks.append(_heading_2("4. Stuck-Topic Interventions (3+ Reschedules)"))
        for iv in plan.interventions:
            topic = t_map.get(iv.topic_id)
            topic_url = _notion_page_url(iv.topic_id, topic.url if topic else "")
            parts = [
                _rich_text("⚠️ ", bold=True),
                _link_text(iv.title, topic_url, bold=True),
                _rich_text(
                    f" (rescheduled {iv.times_rescheduled}x): {iv.diagnosis} → 15m Micro-task: {iv.micro_task_15m}"
                ),
            ]
            parts.extend(_topic_meta_parts(topic, m_map, include_module=False))
            blocks.append(_bullet_parts(parts))

    if plan.reschedule_decisions:
        blocks.append(_heading_2("5. Backlog Smoothly Deferred"))
        for res in plan.reschedule_decisions[:10]:
            topic = t_map.get(res.topic_id)
            label = topic.title if topic else f"{res.topic_id[:8]}…"
            topic_url = _notion_page_url(res.topic_id, topic.url if topic else "")
            parts = [
                _link_text(label, topic_url, bold=True),
                _rich_text(f": Moved to {res.new_scheduled_date} — {res.reason}"),
            ]
            parts.extend(_topic_meta_parts(topic, m_map, include_module=False))
            blocks.append(_bullet_parts(parts))

    blocks.append(_heading_2(f"6. Filtered Flashcard Queue ({len(due_flashcards)} due)"))
    if due_flashcards:
        for card in due_flashcards:
            card_url = _notion_page_url(card.id, card.url)
            blocks.append(
                _bullet_parts(
                    [
                        _link_text(card.front, card_url),
                        _rich_text(f" (Box {card.box})"),
                    ]
                )
            )
    else:
        blocks.append(_paragraph("No due flashcards for today's active topics."))

    blocks.append(_heading_2("7. Minimum Day Fallback"))
    blocks.append(
        _paragraph(
            "If energy drops today, complete just 25 minutes on your Deep hour starter task + 5 Box-1 flashcards to protect your streak."
        )
    )

    if plan.active_recall_questions:
        blocks.append(_heading_2("8. Active Recall Check"))
        for q in plan.active_recall_questions:
            matched_topic = _find_topic_by_title(q.topic, t_map)
            if matched_topic:
                topic_url = _notion_page_url(matched_topic.id, matched_topic.url)
                parts = [
                    _rich_text("[", bold=True),
                    _link_text(q.topic, topic_url, bold=True),
                    _rich_text("] ", bold=True),
                    _rich_text(f"{q.question} (Hint: {q.hint})"),
                ]
                blocks.append(_bullet_parts(parts))
            else:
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
    topics_by_id: dict[str, TopicItem] | None = None,
    modules_by_id: dict[str, ModuleItem] | None = None,
    missed_topics: list[TopicItem] | None = None,
) -> str:
    """Render readable Markdown briefing with clickable links for --dry-run stdout."""
    t_map = topics_by_id or {}
    m_map = modules_by_id or {}
    left_over = missed_topics or []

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
        exam_link = _md_link(exam_today.title, _notion_page_url(exam_today.id, exam_today.url))
        lines.extend([
            "## Saturday Weekly Exam",
            f"- **{exam_link}** (Status: {exam_today.status})",
            "",
        ])

    lines.append("## Today's Sprint (Chapters & Topics to Read)")
    for item in plan.selected_topics:
        topic = t_map.get(item.topic_id)
        topic_link = _md_link(item.title, _notion_page_url(item.topic_id, topic.url if topic else ""))
        meta = _topic_meta_md(topic, m_map)
        done_when = f" | Done when: {topic.done_when.strip()}" if topic and topic.done_when.strip() else ""
        lines.append(
            f"- **[{item.block_type}]** {topic_link} ({item.effort_points} pts) — {item.reason}{meta}{done_when}"
        )
    lines.append("")

    lines.append("## Left Over From Yesterday (Missed Topics)")
    if left_over:
        for missed in left_over:
            missed_link = _md_link(missed.title, _notion_page_url(missed.id, missed.url))
            meta = _topic_meta_md(missed, m_map, include_module=False)
            lines.append(
                f"- ⚠️ {missed_link} ({missed.effort_points} pts) — Status: {missed.status} | Mastery: {missed.mastery} | Rescheduled: {missed.times_rescheduled}x{meta}"
            )
    else:
        lines.append("- No missed topics from yesterday's sprint.")
    lines.append("")

    if plan.interventions:
        lines.append("## Stuck-Topic Interventions")
        for iv in plan.interventions:
            topic = t_map.get(iv.topic_id)
            topic_link = _md_link(iv.title, _notion_page_url(iv.topic_id, topic.url if topic else ""))
            meta = _topic_meta_md(topic, m_map, include_module=False)
            lines.append(
                f"- **{topic_link}** ({iv.times_rescheduled}x): {iv.diagnosis} | 15m Micro-task: {iv.micro_task_15m}{meta}"
            )
        lines.append("")

    if plan.reschedule_decisions:
        lines.append("## Backlog Smoothly Deferred")
        for res in plan.reschedule_decisions[:10]:
            topic = t_map.get(res.topic_id)
            label = topic.title if topic else f"{res.topic_id[:8]}…"
            topic_link = _md_link(label, _notion_page_url(res.topic_id, topic.url if topic else ""))
            meta = _topic_meta_md(topic, m_map, include_module=False)
            lines.append(
                f"- {topic_link}: Moved to {res.new_scheduled_date} — {res.reason}{meta}"
            )
        lines.append("")

    lines.append(f"## Filtered Flashcards ({len(due_flashcards)} due)")
    for card in due_flashcards:
        card_link = _md_link(card.front, _notion_page_url(card.id, card.url))
        lines.append(f"- [Box {card.box}] {card_link}")
    if not due_flashcards:
        lines.append("- None due today.")
    lines.append("")

    if plan.active_recall_questions:
        lines.append("## Active Recall Check")
        for q in plan.active_recall_questions:
            matched_topic = _find_topic_by_title(q.topic, t_map)
            if matched_topic:
                q_label = _md_link(q.topic, _notion_page_url(matched_topic.id, matched_topic.url))
            else:
                q_label = q.topic
            lines.append(f"- **[{q_label}]** {q.question} *(Hint: {q.hint})*")

    return "\n".join(lines)


def _heading_3(text: str) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "heading_3",
        "heading_3": {"rich_text": [_rich_text(text)]},
    }


def render_exam_grading_blocks(
    *,
    exam_title: str,
    grading: ExamGradingResponse,
    summary: ExamScoreSummary,
    run_date: date,
    marker_heading: str = "AI Grading Report",
) -> list[dict[str, Any]]:
    """Render Notion blocks for the AI Grading Report appended to an exam page.

    For Wrong and Partial answers, Correct answer is ALWAYS rendered before Why you were wrong.
    """
    weak_str = ", ".join(grading.weak_topics) if grading.weak_topics else "None flagged"
    callout_color = (
        "green_background"
        if summary.result == "Pass"
        else "red_background"
        if summary.score_percent < 50
        else "yellow_background"
    )
    blocks: list[dict[str, Any]] = [
        _heading_2(marker_heading),
        _callout(
            "📊",
            f"{exam_title} — Score: {summary.score_percent}/100 ({summary.result}) | Graded: {run_date.isoformat()}\n"
            f"✅ Right: {summary.right_count} · 🟡 Partial: {summary.partial_count} · "
            f"❌ Wrong: {summary.wrong_count} · ⬜ Unanswered: {summary.unanswered_count}\n"
            f"Weak topics: {weak_str}",
            color=callout_color,
        ),
        _paragraph(grading.overall_summary, bold_prefix="Summary: "),
    ]

    for q in grading.questions:
        if q.verdict == "Right":
            icon = "✅"
        elif q.verdict == "Partial":
            icon = "🟡"
        elif q.verdict == "Wrong":
            icon = "❌"
        else:
            icon = "⬜"

        blocks.append(_heading_3(f"{icon} Q{q.number}: {q.question} — {q.verdict}"))
        if q.user_answer.strip():
            blocks.append(_bullet(q.user_answer.strip(), bold_prefix="Your answer: "))
        else:
            blocks.append(_bullet("No answer provided.", bold_prefix="Your answer: "))

        if q.verdict in ("Wrong", "Partial"):
            # STRICT ORDER: Correct answer FIRST, then Why you were wrong.
            blocks.append(
                _bullet_parts(
                    [
                        _rich_text("Correct answer: ", bold=True, color="green"),
                        _rich_text(q.correct_answer.strip()),
                    ]
                )
            )
            blocks.append(
                _bullet_parts(
                    [
                        _rich_text("Why you were wrong: ", bold=True, color="red"),
                        _rich_text(q.why_wrong.strip()),
                    ]
                )
            )
        elif q.verdict == "Right" and q.correct_answer.strip():
            blocks.append(_bullet(q.correct_answer.strip(), bold_prefix="Note: "))

    return blocks


def render_exam_grading_markdown(
    *,
    exam_title: str,
    grading: ExamGradingResponse,
    summary: ExamScoreSummary,
    run_date: date,
    marker_heading: str = "AI Grading Report",
) -> str:
    """Render readable Markdown grading report for --dry-run stdout."""
    weak_str = ", ".join(grading.weak_topics) if grading.weak_topics else "None flagged"
    lines: list[str] = [
        f"## {marker_heading}",
        f"- **Exam:** {exam_title} | **Graded:** {run_date.isoformat()}",
        f"- **Score:** {summary.score_percent}/100 ({summary.result})",
        f"- **Breakdown:** ✅ Right: {summary.right_count} · 🟡 Partial: {summary.partial_count} · ❌ Wrong: {summary.wrong_count} · ⬜ Unanswered: {summary.unanswered_count}",
        f"- **Weak topics:** {weak_str}",
        f"- **Summary:** {grading.overall_summary}",
        "",
    ]
    for q in grading.questions:
        icon = {"Right": "✅", "Partial": "🟡", "Wrong": "❌"}.get(q.verdict, "⬜")
        lines.append(f"### {icon} Q{q.number}: {q.question} — {q.verdict}")
        ans = q.user_answer.strip() or "No answer provided."
        lines.append(f"- **Your answer:** {ans}")
        if q.verdict in ("Wrong", "Partial"):
            lines.append(f"- **Correct answer:** {q.correct_answer.strip()}")
            lines.append(f"- **Why you were wrong:** {q.why_wrong.strip()}")
        elif q.verdict == "Right" and q.correct_answer.strip():
            lines.append(f"- **Note:** {q.correct_answer.strip()}")
        lines.append("")
    return "\n".join(lines).strip()

