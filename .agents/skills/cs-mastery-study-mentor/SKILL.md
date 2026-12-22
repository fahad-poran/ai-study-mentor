---
name: cs-mastery-study-mentor
description: Run, maintain, troubleshoot, and extend the Dynamic AI Study Mentor (CS Mastery HQ) — Notion API + Gemini + GitHub Actions adaptive study planner.
---

# CS Mastery HQ — Dynamic AI Study Mentor Skill

Use this skill whenever the user asks about, wants to run, debug, or add new features to their **Dynamic AI Study Mentor** (`ai-study-mentor`) connected to **CS Mastery HQ** in Notion.

---

## 1. Repository & Stack

- **Local Workspace:** `/Users/abdullahalfahad/Family Project/ai study planner/ai-study-mentor`
- **Python Environment:** `.venv` (`Python 3.12+`, `pydantic>=2.8,<3`, `pytest>=8.0`, standard-library `urllib.request` + `zoneinfo`)
- **Notion API Version:** Pinned to `2022-06-28` in `study_mentor/config.py`
- **AI Provider:** Provider-agnostic (`gemini` default `gemini-3-flash-preview` with fallback chain, or `openai` `gpt-4o-mini`); deterministic fallback scheduler if AI is unavailable or returns invalid JSON after 1 retry.

### Package Layout (`study_mentor/`)
- `config.py` — Env var loader (auto-loads `.env` if present), `NOTION_API_VERSION`, model defaults (`AI_MODEL`, `AI_WEEKLY_MODEL`), caps (`6` pts normal, `2` pts minimum day).
- `schemas.py` — Pydantic v2 contracts (`MentorPlanResponse`, `WeeklyRollupResponse`, `SprintSnapshot`, `ScoreBreakdown`, `PaceForecast`).
- `notion_client.py` — Notion `2022-06-28` client (`check_schema` auto-detects `Topics.Status` as `status` or `select`; `Study Sessions` uses `Logged`, `Minutes`, `Type`, `Focus`; idempotent `upsert_daily_mentor_log()`).
- `ai_client.py` — Structured JSON LLM calls with 1 retry and business-rule validation.
- `engine.py` — Deterministic 0–100 scoring, pace forecast, anti-overload backlog distributor, Leitner Box flashcard filter (max 15/day), Saturday Weekly Exam mode, and `fallback_schedule()`.
- `renderer.py` & `notifier.py` — Notion block + stdout Markdown rendering; optional Telegram/Discord notifications.
- `runners.py` & `__main__.py` — CLI orchestration (`check-schema`, `run-daily`, `run-weekly`).

---

## 2. CS Mastery HQ Notion Database IDs (No Secrets Stored Here)

- `NOTION_TOPICS_DB_ID`: `42c5dbb3-af66-81c3-9756-d8356b2f468c`
- `NOTION_MODULES_DB_ID`: `42c5dbb3-af66-8195-a8fd-cf8bd5482a81`
- `NOTION_SESSIONS_DB_ID`: `42c5dbb3-af66-8166-9dd8-e63e01c90c14`
- `NOTION_FLASHCARDS_DB_ID`: `42c5dbb3-af66-81dc-a7f2-c9af1593e78e`
- `NOTION_EXAMS_DB_ID`: `42c5dbb3-af66-81f2-be73-d4da9bd83fc8`
- `NOTION_MENTOR_LOGS_DB_ID`: `43e5dbb3-af66-8136-b818-d7f8dc37061c`
- `NOTION_MENTOR_MEMORY_DB_ID`: `43e5dbb3-af66-818c-bcfa-fd797698328b`

*(Secrets `NOTION_TOKEN` and `GEMINI_API_KEY` live in gitignored `.env` locally and in GitHub Repository Secrets.)*

---

## 3. Common Commands

```bash
cd "/Users/abdullahalfahad/Family Project/ai study planner/ai-study-mentor"

# Run unit tests
.venv/bin/pytest -v

# Validate Notion schema & DB connectivity
.venv/bin/python -m study_mentor check-schema

# Dry-run daily mentor (no Notion mutations)
.venv/bin/python -m study_mentor run-daily --mode normal --dry-run

# Live daily run (normal | minimum_day | bonus)
.venv/bin/python -m study_mentor run-daily --mode normal

# Weekly Sunday rollup
.venv/bin/python -m study_mentor run-weekly --dry-run
.venv/bin/python -m study_mentor run-weekly
```

---

## 4. Automation & Reminders

- `.github/workflows/daily-mentor.yml`: Runs daily at `00:15 UTC` (**6:15 AM Asia/Dhaka**) + `workflow_dispatch`, and posts a GitHub Mobile `@mention` notification on the `mentor-digest` issue.
- `.github/workflows/weekly-rollup.yml`: Runs Sundays at `16:00 UTC` (**10:00 PM Asia/Dhaka**).
- `study_mentor_reminder.ics` & `USER_MANUAL.md`: Calendar reminder import and user guide.

---

## 5. Extending Features Safely

1. **Keep Code vs. AI split:** Never let the LLM compute scores, point totals, or raw Notion mutations; keep math in `engine.py` and schema contracts in `schemas.py`.
2. **Preserve idempotency:** Same-day `normal` reruns update the existing `Daily Mentor Logs` page; `bonus` mode excludes today's `Last Sprint Snapshot` topics and never double-increments streaks or `Times Rescheduled`.
3. **Always run `.venv/bin/pytest -v`** after edits.
