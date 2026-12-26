"""Provider-agnostic AI Mentor client (Gemini & OpenAI) with strict Pydantic validation."""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from typing import Any, Callable

from pydantic import ValidationError

from study_mentor.config import FALLBACK_GEMINI_MODELS, MentorConfig
from study_mentor.http_client import http_json_request
from study_mentor.schemas import (
    ExamGradingResponse,
    MentorPlanResponse,
    WeeklyRollupResponse,
)


class AIValidationError(RuntimeError):
    """Raised when the AI provider fails or returns invalid structured output after retry."""


def extract_json_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def call_llm_json(
    prompt: str,
    *,
    provider: str,
    model: str,
    gemini_api_key: str = "",
    openai_api_key: str = "",
) -> str:
    """Call Gemini or OpenAI requesting strict JSON output."""
    if provider == "openai":
        if not openai_api_key:
            raise AIValidationError("OPENAI_API_KEY is not set.")
        status, body = http_json_request(
            "POST",
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {openai_api_key}"},
            payload={
                "model": model,
                "temperature": 0.4,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a strict JSON API. Output only valid JSON matching the requested schema.",
                    },
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=60,
        )
        if status != 200:
            raise AIValidationError(
                f"OpenAI API error (HTTP {status}): {body[:400]}"
            )
        data = json.loads(body)
        return data["choices"][0]["message"]["content"].strip()

    # Default: Gemini
    if not gemini_api_key:
        raise AIValidationError("GEMINI_API_KEY is not set.")

    candidate_models = [model] + [m for m in FALLBACK_GEMINI_MODELS if m != model]
    last_status = 0
    last_body = ""
    for candidate in candidate_models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate}:generateContent"
        status, body = http_json_request(
            "POST",
            url,
            headers={"x-goog-api-key": gemini_api_key},
            payload={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.4,
                    "responseMimeType": "application/json",
                },
            },
            timeout=25,
        )
        if status == 200:
            data = json.loads(body)
            candidates = data.get("candidates") or []
            if candidates:
                parts = candidates[0].get("content", {}).get("parts") or []
                text = "".join(p.get("text", "") for p in parts).strip()
                if text:
                    return text
        last_status, last_body = status, body
        if status in (404, 429, 500, 502, 503, 504):
            print(
                f"[AI] Gemini model '{candidate}' unavailable (HTTP {status}); trying fallback...",
                file=sys.stderr,
            )
            continue
        break

    raise AIValidationError(f"Gemini API error (HTTP {last_status}): {last_body[:400]}")


def _validate_mentor_business_rules(
    plan: MentorPlanResponse,
    *,
    candidate_ids: set[str],
    point_cap: int,
    today: date,
    mode: str,
) -> None:
    total_pts = sum(t.effort_points for t in plan.selected_topics)
    if total_pts > point_cap:
        raise ValueError(
            f"Selected topics total {total_pts} points, exceeding cap {point_cap}."
        )
    for item in plan.selected_topics:
        if item.topic_id not in candidate_ids:
            raise ValueError(
                f"Selected topic_id '{item.topic_id}' is not in the candidate pool."
            )
    if plan.selected_topics and mode in ("normal", "bonus"):
        deep_count = sum(
            1 for t in plan.selected_topics if t.block_type == "Deep hour"
        )
        if deep_count != 1:
            raise ValueError(
                f"Expected exactly 1 'Deep hour' topic in {mode} mode, got {deep_count}."
            )
    for res in plan.reschedule_decisions:
        if res.topic_id not in candidate_ids:
            raise ValueError(
                f"Reschedule topic_id '{res.topic_id}' is not in the candidate pool."
            )
        new_d = date.fromisoformat(res.new_scheduled_date)
        if new_d <= today:
            raise ValueError(
                f"Reschedule date {res.new_scheduled_date} must be after today ({today.isoformat()})."
            )


class AIClient:
    """High-level AI Mentor client with 1-retry structured validation."""

    def __init__(
        self,
        config: MentorConfig,
        llm_fn: Callable[..., str] | None = None,
    ) -> None:
        self.config = config
        self._llm_fn = llm_fn or call_llm_json

    def generate_daily_plan(
        self,
        *,
        payload: dict[str, Any],
        candidate_ids: set[str],
        point_cap: int,
        today: date,
        mode: str,
    ) -> MentorPlanResponse:
        if not candidate_ids:
            raise AIValidationError("Candidate pool is empty; skipping AI call.")

        base_prompt = _build_daily_prompt(payload, point_cap=point_cap, mode=mode)
        feedback: str | None = None
        last_err: Exception | None = None

        for attempt in range(2):  # initial attempt + 1 retry
            prompt = (
                base_prompt
                if feedback is None
                else f"{base_prompt}\n\nCORRECTION REQUIRED FROM PREVIOUS ATTEMPT:\n{feedback}"
            )
            try:
                raw = self._llm_fn(
                    prompt,
                    provider=self.config.ai_provider,
                    model=self.config.ai_model,
                    gemini_api_key=self.config.gemini_api_key,
                    openai_api_key=self.config.openai_api_key,
                )
                cleaned = extract_json_text(raw)
                plan = MentorPlanResponse.model_validate_json(cleaned)
                _validate_mentor_business_rules(
                    plan,
                    candidate_ids=candidate_ids,
                    point_cap=point_cap,
                    today=today,
                    mode=mode,
                )
                return plan
            except (ValidationError, ValueError, json.JSONDecodeError, KeyError) as err:
                last_err = err
                feedback = str(err)
                print(
                    f"[AI] Daily plan validation failed (attempt {attempt + 1}/2): {err}",
                    file=sys.stderr,
                )
            except AIValidationError:
                raise

        raise AIValidationError(
            f"AI daily plan failed validation after 1 retry: {last_err}"
        )

    def generate_weekly_rollup(self, payload: dict[str, Any]) -> WeeklyRollupResponse:
        base_prompt = _build_weekly_prompt(payload)
        feedback: str | None = None
        last_err: Exception | None = None

        for attempt in range(2):
            prompt = (
                base_prompt
                if feedback is None
                else f"{base_prompt}\n\nCORRECTION REQUIRED:\n{feedback}"
            )
            try:
                raw = self._llm_fn(
                    prompt,
                    provider=self.config.ai_provider,
                    model=self.config.ai_weekly_model,
                    gemini_api_key=self.config.gemini_api_key,
                    openai_api_key=self.config.openai_api_key,
                )
                cleaned = extract_json_text(raw)
                return WeeklyRollupResponse.model_validate_json(cleaned)
            except (ValidationError, ValueError, json.JSONDecodeError, KeyError) as err:
                last_err = err
                feedback = str(err)
                print(
                    f"[AI] Weekly rollup validation failed (attempt {attempt + 1}/2): {err}",
                    file=sys.stderr,
                )
            except AIValidationError:
                raise

        raise AIValidationError(
            f"AI weekly rollup failed validation after 1 retry: {last_err}"
        )

    def grade_exam_page(
        self,
        *,
        exam_title: str,
        page_text: str,
    ) -> ExamGradingResponse:
        if not page_text.strip():
            raise AIValidationError(f"Exam page '{exam_title}' is empty.")

        base_prompt = _build_exam_grading_prompt(
            exam_title=exam_title, page_text=page_text
        )
        feedback: str | None = None
        last_err: Exception | None = None

        for attempt in range(2):  # initial attempt + 1 retry
            prompt = (
                base_prompt
                if feedback is None
                else f"{base_prompt}\n\nCORRECTION REQUIRED FROM PREVIOUS ATTEMPT:\n{feedback}"
            )
            try:
                raw = self._llm_fn(
                    prompt,
                    provider=self.config.ai_provider,
                    model=self.config.ai_model,
                    gemini_api_key=self.config.gemini_api_key,
                    openai_api_key=self.config.openai_api_key,
                )
                cleaned = extract_json_text(raw)
                grading = ExamGradingResponse.model_validate_json(cleaned)
                _validate_exam_grading(grading)
                return grading
            except (ValidationError, ValueError, json.JSONDecodeError, KeyError) as err:
                last_err = err
                feedback = str(err)
                print(
                    f"[AI] Exam grading validation failed (attempt {attempt + 1}/2): {err}",
                    file=sys.stderr,
                )
            except AIValidationError:
                raise

        raise AIValidationError(
            f"AI exam grading failed validation after 1 retry: {last_err}"
        )


def _build_daily_prompt(
    payload: dict[str, Any], *, point_cap: int, mode: str
) -> str:
    return f"""You are the Dynamic AI Study Mentor for CS Mastery HQ.
Your job is to select today's study topics from the provided candidate pool, smooth out any deferred backlog across future days, intervene on stuck topics (times_rescheduled >= 3), and write concise adaptive coaching.

RULES:
1. Total effort_points of `selected_topics` MUST be <= {point_cap}.
2. Every `topic_id` in `selected_topics` and `reschedule_decisions` MUST come verbatim from `candidates`.
3. In `normal` or `bonus` mode (when candidates are non-empty), designate EXACTLY 1 topic as `"block_type": "Deep hour"` and the rest as `"Supporting"`.
4. Tone mode must match trajectory: `"Hype"` when ahead, `"Strategist"` when steady/on-pace, `"Firm Accountability"` when slipping 2+ days behind.
5. For any candidate with `times_rescheduled >= 3`, include an entry in `interventions` with a concrete 15-minute starter micro-task (`micro_task_15m`).
6. Include 0 to 3 targeted `active_recall_questions` based on recently completed/in-progress topics.
7. Output ONLY valid JSON matching the exact schema below.

SCHEMA:
{{
  "tone_mode": "Hype" | "Strategist" | "Firm Accountability",
  "selected_topics": [
    {{
      "topic_id": "...",
      "title": "...",
      "block_type": "Deep hour" | "Supporting",
      "effort_points": 2,
      "reason": "..."
    }}
  ],
  "reschedule_decisions": [
    {{
      "topic_id": "...",
      "new_scheduled_date": "YYYY-MM-DD",
      "reason": "..."
    }}
  ],
  "interventions": [
    {{
      "topic_id": "...",
      "title": "...",
      "times_rescheduled": 3,
      "diagnosis": "...",
      "micro_task_15m": "..."
    }}
  ],
  "coaching_message": "...",
  "active_recall_questions": [
    {{
      "topic": "...",
      "question": "...",
      "hint": "..."
    }}
  ]
}}

CONTEXT PAYLOAD:
{json.dumps(payload, ensure_ascii=False, indent=2)}"""


def _build_weekly_prompt(payload: dict[str, Any]) -> str:
    return f"""You are the Dynamic AI Study Mentor performing the Sunday night Weekly Memory Rollup.
Summarize the past 7 days of study logs, sessions, and Saturday weekly exam into a compact Weekly Student Profile (< 200 words) so future daily runs retain long-term context.

Output ONLY valid JSON matching this schema:
{{
  "weekly_profile_summary": "Under 200 words summarizing momentum, weak tracks, best days, and blockers.",
  "weak_tracks": ["..."],
  "best_study_days": ["..."],
  "recurring_blockers": ["..."]
}}

WEEKLY DATA:
{json.dumps(payload, ensure_ascii=False, indent=2)}"""


def _validate_exam_grading(grading: ExamGradingResponse) -> None:
    if not grading.questions:
        raise ValueError("Exam grading must contain at least 1 question.")
    for q in grading.questions:
        if q.verdict in ("Wrong", "Partial"):
            if not q.correct_answer.strip():
                raise ValueError(
                    f"Question {q.number} is marked '{q.verdict}' but is missing 'correct_answer'."
                )
            if not q.why_wrong.strip():
                raise ValueError(
                    f"Question {q.number} is marked '{q.verdict}' but is missing 'why_wrong'."
                )


def _build_exam_grading_prompt(*, exam_title: str, page_text: str) -> str:
    return f"""You are a strict, fair Computer Science examiner grading a student's Notion exam page.
Read every question on the page and pair it with the student's written or selected answer (answers may appear below questions, after "Answer:", inside toggles, bullets, or checked checkboxes `[x]`).

RULES:
1. Return one entry in `questions` for every exam question found on the page, numbered in order starting from 1.
2. Assign `verdict` strictly as one of: `"Right"`, `"Wrong"`, `"Partial"`, or `"Unanswered"`.
   - Use `"Unanswered"` if the student wrote no answer for that question.
   - Use `"Right"` only when the core concept is accurate and complete.
   - Use `"Partial"` when the answer is partly right but misses an important detail.
   - Use `"Wrong"` when the answer is factually incorrect or misses the main concept.
3. For EVERY `"Wrong"` or `"Partial"` question:
   - `correct_answer` MUST contain the clear, concise correct answer (this will be shown to the student FIRST).
   - `why_wrong` MUST clearly explain WHY the student's answer is wrong or incomplete (addressing their actual wording/misconception).
4. For `"Right"` questions, keep `correct_answer` and `why_wrong` empty strings `""` (or a brief reinforcement only if helpful).
5. List concise `weak_topics` (short topic names from Wrong/Partial questions) to feed into future study planning.
6. Output ONLY valid JSON matching the exact schema below.

SCHEMA:
{{
  "overall_summary": "2-3 sentence assessment of performance and focus areas.",
  "questions": [
    {{
      "number": 1,
      "question": "Full or concise question text",
      "user_answer": "Student's answer verbatim (or empty string if unanswered)",
      "verdict": "Right" | "Wrong" | "Partial" | "Unanswered",
      "correct_answer": "Required for Wrong/Partial — shown FIRST",
      "why_wrong": "Required for Wrong/Partial — shown AFTER correct_answer",
      "topic_hint": "Short topic tag"
    }}
  ],
  "weak_topics": ["..."]
}}

EXAM TITLE: {exam_title}

EXAM PAGE CONTENT:
{page_text[:24000]}"""

