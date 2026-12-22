# Word of the Day — Office & Engineering English (Notion + Gemini Automation)

Automated daily vocabulary builder tailored for a Bangla-speaking software developer (**ERP / .NET**) working with international clients and engineering teams.

Every morning at **6:30 AM Dhaka time (`00:30 UTC`)**, GitHub Actions runs [`generate_words.py`](./generate_words.py) to:
1. Generate **10 brand-new English words/phrases** via the **Gemini API** (`gemini-3.5-flash-lite` with automatic multi-model Flash failover):
   - **4** general office & meeting words
   - **3** presentation & client-call phrases (e.g., *"To put that into perspective"*, *"Could you elaborate on"*)
   - **3** software engineering & technical terms
   - **3 of the 10** highlighted as **🔥 Must use today**
   - Each entry includes an **accurate, natural Bangla meaning (বাংলা)**, a realistic **office/client/presentation/university example sentence**, and a **2–3 line memory story in simple English**.
2. Validate the JSON schema, 4/3/3 category mix, Bangla script, and deduplicate against every word ever published in [`words_used.json`](./words_used.json) (retrying up to 3 times automatically if needed).
3. Insert the new **`Day N (YYYY-MM-DD): 10 words`** section **right near the top** of Notion page `"Word of the Day - Office & Engineering English"` (`43c5dbb3af6681af883ac13c433623f6`), immediately after the intro line and top divider (using Notion's `after` block parameter, with automatic fallback if unavailable).
4. Commit the updated [`words_used.json`](./words_used.json) and [`day_counter.json`](./day_counter.json) back to the repository so words never repeat and day numbers increment seamlessly (**Day 11** is already published; next scheduled run is **Day 12**).

> **Deep-Dive Architecture & Future Upgrade Guide:** See [`docs/ARCHITECTURE_AND_UPGRADE_GUIDE.md`](./docs/ARCHITECTURE_AND_UPGRADE_GUIDE.md) for internal architecture diagrams, technology choices, and a complete modular blueprint for adding a **Daily AI Programming Knowledge Feed**.

---

## Exact Steps to Add Your GitHub Repository Secrets

GitHub Actions reads `NOTION_TOKEN` and `GEMINI_API_KEY` from encrypted **Repository Secrets** (your keys are never stored in code).

1. Open this repository on **GitHub** in your browser.
2. Click the **Settings** tab (top navigation bar of the repository).
3. In the left sidebar under **Security**, click **Secrets and variables** → **Actions**.
4. Click the green **New repository secret** button and add the first secret:
   - **Name:** `NOTION_TOKEN`
   - **Secret:** Paste your Notion Internal Connection **API token** (starts with `ntn_`, from [Notion Connections](https://www.notion.so/profile/integrations) → **Word of the Day Bot** → **API token**)
   - Click **Add secret**.
5. Click **New repository secret** again and add the second secret:
   - **Name:** `GEMINI_API_KEY`
   - **Secret:** Paste your Free-tier Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)
   - Click **Add secret**.
6. Verify Notion page access once:
   - In Notion, open **"Word of the Day - Office & Engineering English"** → click **`•••`** (top-right) → **Connections** → confirm **`Word of the Day Bot`** is listed.

---

## Running Manually Anytime (GitHub Actions)

1. Go to the **Actions** tab of your GitHub repository.
2. Click **Daily Notion Word of the Day** in the left sidebar.
3. Click the **Run workflow** dropdown (on the right) → click the green **Run workflow** button.
   - To test push notifications safely without updating Notion, enable both **`dry_run`** and **`notify_on_dry_run`**.

---

## GitHub Mobile Push Setup

After each successful run (or on failure), `github-actions[bot]` posts a `@fahad-poran` digest comment on a single pinned issue (**`📚 Daily Word-of-the-Day Notifications`**, labeled `daily-digest`) with today's 3 **🔥 Must use today** words and a 1-tap link to Notion.

To make sure push notifications arrive at **6:30 AM Asia/Dhaka**:
1. Open the **GitHub Mobile** app → **Profile** → **Settings** → **Configure Notifications**.
2. Confirm **Direct mentions** is enabled.
3. Under **Working hours**, ensure notifications are allowed between **6:30 AM and 7:00 AM** Dhaka time.

---

## Cloning to Your Mac & Using the Bundled Antigravity Skill

This repository includes an Antigravity skill at [`.agents/skills/notion-daily-learning/SKILL.md`](./.agents/skills/notion-daily-learning/SKILL.md) (also saved to your Antigravity account). When you clone the repo onto your Mac, Antigravity automatically discovers the skill locally:

```bash
git clone https://github.com/fahad-poran/notion-word-of-the-day.git
cd notion-word-of-the-day

export NOTION_TOKEN="ntn_your_token_here"
export GEMINI_API_KEY="your_gemini_api_key_here"

# Optional dry-run (generates & validates JSON without modifying Notion or state files):
python3 generate_words.py --dry-run

# Live run:
python3 generate_words.py
```

---

## Project Files

| File | Purpose |
| :--- | :--- |
| `generate_words.py` | Zero-dependency Python 3.10+ script for Gemini generation, validation/retries, Notion top-insertion, and state updates |
| `words_used.json` | Persistent list of all words/phrases used so far (seeded + Day 11 = 20 words) |
| `day_counter.json` | Tracks `next_day` (currently `12` after live Day 11 run) and `last_run_date` |
| `requirements.txt` | Dependency manifest (uses Python 3.10+ standard library only) |
| `.github/workflows/daily_words.yml` | Daily `00:30 UTC` (`6:30 AM Asia/Dhaka`) cron + manual `workflow_dispatch` workflow |
| `docs/ARCHITECTURE_AND_UPGRADE_GUIDE.md` | Full system architecture, tech stack breakdown, and Daily AI Programming Knowledge Feed upgrade guide |
| `.agents/skills/notion-daily-learning/SKILL.md` | Reusable Antigravity skill for running, maintaining, and extending the daily feeds |
