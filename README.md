# Dynamic AI Study Mentor (CS Mastery HQ)

Automated daily study mentor connected to your **CS Mastery HQ** Notion workspace. Runs daily via GitHub Actions, computes a deterministic **0–100 Daily Score** and **Pace Forecast**, distributes backlog smoothly within a realistic daily effort cap (**6 Effort Points / ~3 hours**; Minimum Day fallback **2 points**), and publishes an adaptive **Daily Briefing** back to Notion (plus optional Telegram/Discord notifications).

---

## Architecture: Strict Code vs. AI Split

1. **Deterministic Engine (`study_mentor/engine.py`)**:
   - Reads `Topics`, `Modules`, `Study Sessions`, `Flashcards`, `Weekly Exams`, `Daily Mentor Logs`, and `Mentor Memory` via Notion API (`2022-06-28`).
   - Evaluates yesterday's `Last Sprint Snapshot` to detect `Mastery` advancements and increment `Times Rescheduled` **only** for missed sprint tasks.
   - Computes the `0–100` Daily Score (`60` Execution + `20` Deep Hour/Mastery + `20` Retention/Consistency), rolling 7-day velocity, and Pace Forecast.
   - Filters Leitner Box due flashcards (`Box = 1` or overdue by `Last reviewed`), capped at `15/day`.
   - Enforces hard daily workload caps and provides a deterministic fallback scheduler if the AI API fails.
2. **AI Mentor Layer (`study_mentor/ai_client.py`)**:
   - Provider-agnostic (`gemini` default `gemini-flash-latest`, or `openai` `gpt-4o-mini`, plus optional `AI_WEEKLY_MODEL`).
   - Returns **Pydantic v2** validated JSON (`MentorPlanResponse`, `WeeklyRollupResponse`) with 1 automatic retry before falling back to the deterministic scheduler.

---

## 1. Notion Setup (CS Mastery HQ)

### A. Connect Your Notion Integration
1. Create an Internal Integration at [Notion Connections](https://www.notion.so/profile/integrations) and copy the `ntn_...` token.
2. Share your **CS Mastery HQ** workspace/databases with that integration (`•••` → **Connections**).

### B. Optional Properties to Add to Existing `Topics` Database
The mentor defaults gracefully if these are absent, but adding them unlocks full adaptive tracking:
- `Effort Points` (**Number**, default `2`)
- `Times Rescheduled` (**Number**, default `0`)
- `Priority` (**Select**: `Core`, `Optional`)
- `Blocker Note` (**Rich text**)

*(Note: `Topics.Status` is auto-detected as either Notion `status` or `select`.)*

### C. Create Two New Notion Databases

#### 1. `Daily Mentor Logs`
- `Name` (**Title**)
- `Date` (**Date**)
- `Daily Score` (**Number**)
- `Planned Points` (**Number**)
- `Completed Points` (**Number**)
- `Mode` (**Select**: `Normal`, `Minimum Day`, `Bonus`, `Exam Day`)
- `Pace Forecast` (**Rich text**)
- `Tone Mode` (**Select**: `Hype`, `Strategist`, `Firm Accountability`)

#### 2. `Mentor Memory` (1-Row Config Database)
Create 1 row (e.g., `CS Mastery HQ Memory`) with:
- `Name` (**Title**)
- `Daily Point Cap` (**Number**, e.g. `6`)
- `Target End Date` (**Date**, e.g. `2027-12-31`)
- `Current Streak` (**Number**, start at `0`)
- `Weekly Student Profile` (**Rich text**)
- `Last Weekly Rollup` (**Date**)
- `Last Sprint Snapshot` (**Rich text** — managed automatically by the script)

---

## 2. GitHub Secrets & Variables

Add these under **Settings → Secrets and variables → Actions**:

### Required Secrets
- `NOTION_TOKEN`
- `NOTION_TOPICS_DB_ID`
- `NOTION_MODULES_DB_ID`
- `NOTION_SESSIONS_DB_ID`
- `NOTION_FLASHCARDS_DB_ID`
- `NOTION_EXAMS_DB_ID`
- `NOTION_MENTOR_LOGS_DB_ID`
- `NOTION_MENTOR_MEMORY_DB_ID`
- `GEMINI_API_KEY` *(or `OPENAI_API_KEY` if `AI_PROVIDER=openai`)*

### Optional Secrets (Push Notifications)
- `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID`
- `DISCORD_WEBHOOK_URL`

### Optional Repository Variables
- `AI_PROVIDER`: `gemini` (default) or `openai`
- `AI_MODEL`: `gemini-flash-latest` (default)
- `AI_WEEKLY_MODEL`: optional override for Sunday rollup
- `MENTOR_TIMEZONE`: `Asia/Dhaka` (default)

---

## 3. CLI Usage & Local Testing

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 1. Validate Notion token, DB IDs, and schema:
python3 -m study_mentor check-schema

# 2. Dry-run daily mentor (prints JSON plan + Markdown briefing, no Notion writes):
python3 -m study_mentor run-daily --mode normal --dry-run

# 3. Live daily run (or bonus / minimum_day):
python3 -m study_mentor run-daily --mode normal
python3 -m study_mentor run-daily --mode bonus
python3 -m study_mentor run-daily --mode minimum_day

# 4. Weekly Sunday rollup:
python3 -m study_mentor run-weekly --dry-run
python3 -m study_mentor run-weekly

# 5. Run unit tests:
pytest -v
```
