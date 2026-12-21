# Architecture, Technology & Upgrade Guide

This document explains **what** the Daily Notion Word-of-the-Day application does, **how to use it**, **how it works under the hood**, **what technology powers it**, and **which exact sections to modify** when upgrading it — including adding an autonomous **Daily AI Programming Knowledge Feed**.

---

## 1. Application Overview

**Word of the Day — Office & Engineering English** is a serverless daily automation built for a Bangla-speaking software engineer (**ERP / .NET**) who collaborates with international clients and engineering teams.

Every morning at **6:30 AM Dhaka time (`00:30 UTC`)**, before your 7:00 AM study reminder, the system automatically:
1. Generates **10 brand-new, high-frequency American/British professional English words and phrases**:
   - **4** Office & Meeting terms
   - **3** Presentation & Foreign Client-Call phrases
   - **3** Software Engineering & Technical terms
2. Marks **3 of the 10** as **🔥 Must use today** so you have concrete speaking targets for that day's standup or client meeting.
3. Provides an accurate, natural **Bangla meaning (বাংলা)**, a realistic **workplace/university example sentence**, and a **2–3 line memory story in simple English** for each item.
4. Inserts the new **`Day N (YYYY-MM-DD): 10 words`** section **at the top of your Notion page** (`43c5dbb3af6681af883ac13c433623f6`), right underneath your intro line and top divider, so the newest day is always the first thing you see when opening Notion.
5. Saves all 10 newly published words into `words_used.json` and increments `day_counter.json`, committing both back to GitHub so no word is ever repeated.

---

## 2. How to Use It

### A. One-Time GitHub Secrets Setup
1. Open your GitHub repository → **Settings** → **Secrets and variables** → **Actions**.
2. Click **New repository secret** and add:
   - `NOTION_TOKEN` — Your Notion Internal Connection **API token** (`ntn_...`) for **Word of the Day Bot**.
   - `GEMINI_API_KEY` — Your Google AI Studio API key (works on the \$0 Free Tier).

### B. Automatic Daily Schedule & Manual Trigger
- **Automatic:** Runs every day at `00:30 UTC` (`06:30 AM Asia/Dhaka`) via `.github/workflows/daily_words.yml`.
- **On-Demand (Anytime):** Open your GitHub repo → **Actions** → **Daily Notion Word of the Day** → **Run workflow**.

### C. Cloning to Your Mac & Using the Antigravity Skill
Because this project includes a bundled Antigravity skill at `.agents/skills/notion-daily-learning/SKILL.md` (and is also saved to your Antigravity account), cloning the repository onto your Mac gives both you and Antigravity full project context locally:

```bash
git clone https://github.com/fahad-poran/notion-word-of-the-day.git
cd notion-word-of-the-day

# Test generation without touching Notion or state files:
GEMINI_API_KEY="your_key" python3 generate_words.py --dry-run

# Run a live update into Notion locally:
NOTION_TOKEN="ntn_..." GEMINI_API_KEY="your_key" python3 generate_words.py
```

---

## 3. How It Works Under the Hood

```mermaid
flowchart TD
    A["GitHub Actions Cron (00:30 UTC / 6:30 AM Dhaka)<br/>or Manual workflow_dispatch"] --> B["Load words_used.json & day_counter.json"]
    B --> C["Verify Notion Page & Locate Top Divider Anchor<br/>find_top_insertion_anchor()"]
    C --> D["Build Persona Prompt with Full Used-Words List<br/>build_prompt()"]
    D --> E["Call Gemini API (Structured JSON Output)<br/>call_gemini_json() + Multi-Model Fallback"]
    E --> F{"Validate JSON Schema, 4/3/3 Mix,<br/>Bangla Script, 3 Must-Use & Zero Duplicates"}
    F -- "Invalid or Duplicate (Retry <= 3)" --> G["Attach Specific Error Feedback to Prompt"]
    G --> D
    F -- "Valid (10 Unique Items)" --> H["Build 23 Compact Notion Blocks<br/>build_notion_blocks()"]
    H --> I["PATCH /v1/blocks/{page_id}/children<br/>with 'after': top_divider_block_id"]
    I --> J["Save Updated words_used.json & day_counter.json"]
    J --> K["Git Commit & Push State Back to main"]
```

### Step-by-Step Execution Lifecycle (`generate_words.py`)
1. **Fail-Fast Notion Anchor Check (`find_top_insertion_anchor`)**:
   Before spending any Gemini quota, the script fetches the first blocks of Notion page `43c5dbb3af6681af883ac13c433623f6` and locates the permanent top `divider` block right below your intro paragraph (`"Read one entry every morning..."`). Because every new day is inserted *after* that top divider, **Day 12** automatically lands above **Day 11**, **Day 13** lands above **Day 12**, and so on.
2. **Context-Aware Prompting (`build_prompt`)**:
   Builds a prompt specifically calibrated for an ERP / .NET software developer speaking with native American/British clients, embedding the full `words_used.json` list so Gemini knows every word/phrase to avoid.
3. **Resilient Multi-Model Gemini Client (`call_gemini_json`)**:
   Requests strict JSON output (`application/json`) starting with `gemini-3.5-flash-lite` and automatically falling back across `FALLBACK_GEMINI_MODELS` (`gemini-3.5-flash`, `gemini-3.6-flash`, `gemini-flash-lite-latest`, `gemini-flash-latest`) if any model experiences a temporary `503` demand spike, `429` rate limit, or `404` deprecation. Supports both native `x-goog-api-key` and OpenAI-compatible `Authorization: Bearer` endpoints.
4. **3-Attempt Self-Healing Validator (`validate_generated_words`)**:
   Verifies:
   - Valid JSON with exact 10-word count
   - Exact `4` (`office_meeting`) + `3` (`presentation_client`) + `3` (`engineering_technical`) distribution
   - Exact `3` items flagged `must_use_today: true`
   - Presence of Bengali Unicode script (`\u0980–\u09FF`) in `bangla_meaning`
   - Case/punctuation-normalized deduplication **plus** multi-word phrase overlap checking (so `"Let me walk you through"` is caught if `"Walk you through"` was already used).
   If any check fails, the exact validation error is injected back into the prompt for up to **3 retries**.
5. **Atomic Top-Insertion (`insert_blocks_into_notion`)**:
   Formats the entire day into **23 compact Notion blocks** (well under Notion's 100-block limit per request) matching your Days 1–10 formatting, and inserts them in a single atomic `PATCH` using `"after": top_divider_id` on `Notion-Version: 2022-06-28` (with automatic fallback to `Notion-Version: 2026-03-11` `position.after_block`, and final fallback to end-of-page append).
6. **Transactional State Save (`save_state` + Git Commit)**:
   `words_used.json` and `day_counter.json` are only updated **after** Notion returns `HTTP 200`, and GitHub Actions commits those two JSON files back to `main`.

---

## 4. Technology Stack Used

| Layer | Technology | Why It Was Chosen |
| :--- | :--- | :--- |
| **Language & Runtime** | **Python 3.12** (Standard Library only: `urllib.request`, `json`, `zoneinfo`, `re`, `argparse`) | Zero third-party package bloat, instant CI startup (<1s), immune to dependency supply-chain breaks, and `zoneinfo` handles `Asia/Dhaka` dates natively. |
| **AI Generation** | **Google Gemini REST API** (`gemini-3.5-flash-lite` + multi-model fallback chain) | Fast structured JSON output (`responseMimeType: application/json`), natural Bangla fluency, and \$0 daily execution on the AI Studio Free Tier. |
| **Knowledge Base UI** | **Notion REST API** (`/v1/blocks/{id}/children`, `2022-06-28` & `2026-03-11`) | Direct block-level control for rich text colors, callouts, dividers, and reverse-chronological top insertion via `after`. |
| **Scheduler & State Store** | **GitHub Actions** (`cron: "30 0 * * *"` + `workflow_dispatch`) & **Git JSON files** | Free cloud scheduling that runs even when your Mac is turned off, with full Git version history of every word ever learned. |
| **AI Developer Tooling** | **Antigravity Skill** (`.agents/skills/notion-daily-learning/SKILL.md`) | Teaches Antigravity how to run, test, and extend this repository on any machine automatically. |

---

## 5. Upgrade Roadmap: Which Sections to Work On

Here is a map of **exact functions and files** to touch for common upgrades, followed by a complete blueprint for your **Daily AI Programming Knowledge Feed**.

### Quick Modification Map

| Upgrade Goal | Exact Section / Function to Edit |
| :--- | :--- |
| Change word count, category mix, or persona focus (e.g., more .NET/Azure terms) | `EXPECTED_CATEGORY_COUNTS`, `CATEGORY_LABELS`, and `build_prompt()` in `generate_words.py` |
| Change how words look in Notion (toggles, tables, audio pronunciation links, databases) | `build_notion_blocks()` in `generate_words.py` |
| Change the daily delivery time | `on.schedule[0].cron` in `.github/workflows/daily_words.yml` |
| Switch to a heavier reasoning model (e.g., Gemini Pro) | `DEFAULT_GEMINI_MODEL` in `generate_words.py` and `GEMINI_MODEL` in `.github/workflows/daily_words.yml` |

---

### Deep-Dive Blueprint: Adding an Autonomous Daily AI Programming Knowledge Feed

When you want the AI to **autonomously choose and teach new software engineering / programming topics every day** (for example: *.NET & C# internals, EF Core & SQL query tuning, ERP ledger & inventory patterns, distributed systems, clean architecture*) and send that feed to you:

```mermaid
flowchart LR
    subgraph SharedCore["Shared Core (core/)"]
        G["gemini_client.py<br/>call_gemini_json()"]
        N["notion_client.py<br/>insert_blocks_into_notion()"]
    end

    subgraph EnglishFeed["Feed 1: English Vocabulary"]
        WState["words_used.json + day_counter.json"] --> WGen["feeds/english_words.py"]
        WGen --> G
        WGen --> N
    end

    subgraph ProgFeed["Feed 2: Daily Programming Knowledge"]
        PState["topics_covered.json + prog_counter.json"] --> PGen["feeds/programming_digest.py"]
        PGen --> G
        PGen --> N2["Notion Programming Page / DB"]
        PGen --> Notify["publishers/notify.py<br/>(Telegram / Email / Discord / RSS)"]
    end
```

#### Sections to Build / Refactor (4 Clean Steps)

1. **Extract Shared API Helpers (`core/gemini.py` & `core/notion.py`)**
   - Move `http_json_request()`, `call_gemini_json()`, `find_top_insertion_anchor()`, and `insert_blocks_into_notion()` out of `generate_words.py` into a `core/` package so both the English generator and the Programming Knowledge generator reuse the exact same retry, multi-model fallback, and Notion insertion logic.

2. **Add Topic Memory State (`topics_covered.json`)**
   - Just like `words_used.json` prevents duplicate vocabulary, create `topics_covered.json` storing `{ "date": "2026-12-22", "track": ".NET & C#", "topic": "Span<T> and zero-allocation parsing" }`.
   - Pass `topics_covered.json` into Gemini so the AI acts as an **autonomous curriculum planner** — rotating across tracks across the week (e.g., *Mon: .NET/C# Internals, Tue: ERP Architecture & Accounting/Inventory Patterns, Wed: SQL Server / PostgreSQL Indexing & Locking, Thu: System Design & Caching, Fri: API Security & Reliability, Sat/Sun: Code Refactoring Case Studies*).

3. **Build the Programming Feed Generator (`generate_programming_feed.py`)**
   - Have Gemini output structured JSON for 1–3 deep, practical engineering lessons per day:
     - `title` & `track`
     - `real_world_problem` (e.g., *"Why duplicate ERP invoice submissions happen under network retries"*)
     - `concept_explanation` (clear English + concise `bangla_key_takeaway`)
     - `code_snippet` (`language`: `"c#"` or `"sql"`, rendered in Notion using Notion's native `"type": "code"` syntax-highlighted block!)
     - `production_checklist` (2–3 bullet points you can apply at work or quote in architecture discussions)

4. **Add Multi-Channel Feed Delivery (`publishers/` + `.github/workflows/`)**
   - **Notion Page or Notion Database:** Publish to a dedicated *"Daily Engineering Feed"* Notion page (using `after` top-divider insertion) or a filterable Notion Database (`POST /v1/pages` with `Track` and `Difficulty` select tags).
   - **Direct Push Notification to Your Phone/Inbox:** Add a 30-line webhook sender in `publishers/notify.py`:
     - **Telegram Bot** (`POST https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/sendMessage` — instant mobile morning digest!),
     - **Email** (via Gmail SMTP / Resend API), or
     - **Slack / Discord Webhook**.
   - **GitHub Actions Schedule:** Either add a second step to `.github/workflows/daily_words.yml` (so both feeds arrive at 6:30 AM Dhaka time and commit `words_used.json` + `topics_covered.json` together) or add `.github/workflows/daily_programming_feed.yml` on its own schedule (e.g., lunchtime or 8:00 PM evening reading!).
