"""Optional Telegram Bot API & Discord Webhook push notifications."""

from __future__ import annotations

import sys
from datetime import date

from study_mentor.config import MentorConfig
from study_mentor.http_client import http_json_request
from study_mentor.schemas import MentorPlanResponse, PaceForecast, ScoreBreakdown


def format_morning_message(
    *,
    run_date: date,
    mode_label: str,
    score: ScoreBreakdown,
    pace: PaceForecast,
    plan: MentorPlanResponse,
    notion_log_id: str | None = None,
) -> str:
    deep = next(
        (t.title for t in plan.selected_topics if t.block_type == "Deep hour"),
        plan.selected_topics[0].title if plan.selected_topics else "Weekly Exam / Review",
    )
    total_pts = sum(t.effort_points for t in plan.selected_topics)
    notion_url = (
        f"https://www.notion.so/{notion_log_id.replace('-', '')}"
        if notion_log_id
        else "https://www.notion.so"
    )
    lines = [
        f"🧠 CS Mastery HQ — {run_date.isoformat()} [{mode_label}]",
        f"📊 Score: {score.daily_score}/100 | Pace: {pace.summary_text}",
        f"🔥 Deep Hour: {deep}",
        f"📋 Sprint: {len(plan.selected_topics)} tasks ({total_pts} pts) | Tone: {plan.tone_mode}",
        f"💬 {plan.coaching_message[:140]}",
        f"🔗 Open Briefing: {notion_url}",
    ]
    return "\n".join(lines)


def send_notifications(
    config: MentorConfig,
    *,
    message: str,
) -> None:
    """Send Telegram and/or Discord notifications if configured; skip silently otherwise."""
    if config.telegram_bot_token and config.telegram_chat_id:
        url = f"https://api.telegram.org/bot{config.telegram_bot_token}/sendMessage"
        status, body = http_json_request(
            "POST",
            url,
            headers={},
            payload={
                "chat_id": config.telegram_chat_id,
                "text": message,
                "disable_web_page_preview": True,
            },
            timeout=20,
        )
        if status == 200:
            print("[Notify] Sent Telegram morning summary.")
        else:
            print(
                f"[Notify] Telegram failed (HTTP {status}): {body[:200]}",
                file=sys.stderr,
            )

    if config.discord_webhook_url:
        status, body = http_json_request(
            "POST",
            config.discord_webhook_url,
            headers={},
            payload={"content": message},
            timeout=20,
        )
        if status in (200, 204):
            print("[Notify] Sent Discord morning summary.")
        else:
            print(
                f"[Notify] Discord failed (HTTP {status}): {body[:200]}",
                file=sys.stderr,
            )
