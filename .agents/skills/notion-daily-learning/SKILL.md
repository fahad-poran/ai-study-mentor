---
name: notion-daily-learning
description: Run, maintain, customize, and extend the Daily Notion English Word-of-the-Day automation and future daily AI Programming Knowledge feeds (Gemini API + Notion API + GitHub Actions).
---

# Notion Daily Learning & Feed Automation Skill

Use this skill whenever the user asks to run, debug, customize, or upgrade their **Notion Word-of-the-Day** project (`notion-word-of-the-day`) or add new daily AI learning feeds (such as a **Daily Programming Knowledge Feed** for .NET, ERP, SQL, and software architecture).

---

## 1. Repository Layout & State Files

- `generate_words.py` — Zero-dependency Python 3.10+ automation script (`urllib.request`, `json`, `zoneinfo`).
- `words_used.json` — JSON array of every English word/phrase published so far. Never remove entries unless intentionally resetting history.
- `day_counter.json` — Tracks `{"next_day": <int>, "last_run_date": "YYYY-MM-DD"}` in `Asia/Dhaka` timezone.
- `.github/workflows/daily_words.yml` — Runs daily at `00:30 UTC` (`06:30 AM Asia/Dhaka`) and on `workflow_dispatch`, then commits updated state JSON files back to `main`.
- `docs/ARCHITECTURE_AND_UPGRADE_GUIDE.md` — Detailed system architecture, data flow, and extension blueprints.

---

## 2. Running & Testing Safely

1. **Never print or commit secrets** (`NOTION_TOKEN`, `GEMINI_API_KEY`, `GEMINI_FREE_API_KEY`).
2. **Dry-run validation** (tests Gemini prompt, JSON schema, Bangla script check, 4/3/3 category mix, 3 `must_use_today` flags, and duplicate detection without touching Notion or JSON state):
   ```bash
   python3 generate_words.py --dry-run
   ```
3. **Live execution** (verifies Notion top-divider anchor first, generates 10 words, inserts right after the intro & top divider on page `43c5dbb3af6681af883ac13c433623f6`, and updates `words_used.json` + `day_counter.json`):
   ```bash
   python3 generate_words.py
   ```
4. **Triggering via GitHub CLI**:
   ```bash
   gh workflow run daily_words.yml -R fahad-poran/notion-word-of-the-day --ref main
   gh run list -R fahad-poran/notion-word-of-the-day --limit 5
   ```

---

## 3. Upgrading With a Daily Programming Knowledge Feed

When the user asks to add a **Daily Programming Knowledge Feed** (or any additional daily AI feed):

1. **Separate State Tracking:**
   - Create `topics_covered.json` (array of previously generated topic slugs/titles, e.g., `"EF Core AsNoTracking vs Tracking"`, `"Idempotent ERP Ledger Posting"`, `".NET Channels for Background Queues"`) and `prog_day_counter.json` (or unify counters in `day_counter.json` under separate keys).
2. **Modularize Generators & Publishers:**
   - Keep `http_json_request()` and `call_gemini_json()` shared (for example in `core/gemini_client.py` and `core/notion_client.py`).
   - Add `generate_programming_feed.py` (or `feeds/programming_feed.py`) with a structured JSON schema:
     - `topic_title`, `track` (e.g., `.NET & C#`, `ERP & Domain Modeling`, `SQL & Performance`, `System Design`), `why_it_matters`, `deep_dive`, `code_example` (C# / SQL snippet), `bangla_summary`, and `interview_or_client_talking_point`.
   - Validate JSON + check `topics_covered.json` with the same 3-retry feedback loop used in `validate_generated_words()`.
3. **Delivery Channels (`publishers/`):**
   - **Notion Page or Database:** Use `PATCH /v1/blocks/{page_id}/children` with `after` (for a top-chronological feed page) or `POST /v1/pages` into a Notion Database with tags (`Track`, `Difficulty`, `Date`). For code examples, emit Notion `"code"` blocks (`"language": "c#"` or `"sql"`).
   - **Push / Chat / Email Delivery (Optional):** Add a lightweight publisher module using webhook/HTTP APIs (Telegram Bot API `sendMessage`, Discord/Slack Incoming Webhook, or Gmail/Resend HTTP API) using GitHub Actions secrets.
4. **GitHub Actions Integration:**
   - Add a second step (or parallel job / custom cron time) in `.github/workflows/daily_words.yml` and include `topics_covered.json` in the `git add` auto-commit step.
