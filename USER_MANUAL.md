# CS Mastery HQ — Easy User Manual

Welcome to your **Dynamic AI Study Mentor**. Everything runs automatically in the cloud via GitHub Actions and syncs directly with your **CS Mastery HQ** Notion workspace.

---

## 1. When Do GitHub Actions Trigger?

| Workflow | Automatic Schedule (Dhaka Time) | UTC Equivalent | What It Does |
| :--- | :--- | :--- | :--- |
| **Daily AI Study Mentor** (`daily-mentor.yml`) | **Every day at 6:15 AM** | `00:15 UTC` | Scores yesterday's sprint, updates pace forecast, selects today's `<= 6` pt sprint (1 `Deep hour` + supporting tasks), distributes backlog, filters due flashcards, writes today's `Daily Mentor Logs` page, and sends your GitHub Mobile / Telegram notification. |
| **Weekly Mentor Memory Rollup** (`weekly-rollup.yml`) | **Every Sunday at 10:00 PM** | `16:00 UTC` | Summarizes the past 7 days of logs, sessions, and Saturday's Weekly Exam into a `<200-word` `Weekly Student Profile` in `Mentor Memory`. |

> **Note:** GitHub Actions cron jobs can occasionally start 5–15 minutes after the scheduled minute depending on GitHub's runner queue, so setting your calendar reminder for **6:30 AM Dhaka time** ensures your Notion briefing is already waiting for you.

---

## 2. Daily Routine (How to Use It in 60 Seconds)

### Morning (6:30 AM)
1. Open **Notion → Daily Mentor Logs** and open today's page (or tap the link in your **GitHub Mobile** notification).
2. Read **Today's Sprint Plan**:
   - **1 `Deep hour` topic** (your main focused 60-minute block).
   - **Supporting topics** (totaling at most `6` Effort Points).
   - **Filtered Flashcard Queue** (only due cards tied to today's topics, max 15).
   - **Stuck-Topic Interventions** (if any topic was rescheduled 3+ times, you'll get a 15-minute micro-task to break the block).

### While / After Studying
1. In **Topics**, update the topic's:
   - `Status` → `In progress` or `Done`
   - `Mastery` → advance from `Not started` → `Seen` → `Explained from memory` → `Applied in lab` → `Proven in exam`
   - `Blocker Note` → write a short note if you got stuck (the AI reads this tomorrow!).
2. In **Study Sessions**, log your session (`Logged`, `Minutes`, `Type`, `Focus`).
3. In **Flashcards**, update `Box` and `Last reviewed` after reviewing today's queue.
4. **Saturdays:** The mentor automatically switches to **Exam Day** mode and prioritizes your `Weekly Exams` entry.

---

## 3. Running Manually Anytime (Normal, Minimum Day, or Bonus)

1. Go to your GitHub repo → **Actions** tab → **Daily AI Study Mentor** → **Run workflow**.
2. Choose a `mode`:
   - **`normal`** — Standard 6-point day (1 Deep hour + supporting tasks). If you already ran `normal` today, re-running updates today's log cleanly without double-counting your streak.
   - **`minimum_day`** — Busy/low-energy day (2 points / ~25 min) so you protect your streak without piling up guilt.
   - **`bonus`** — Finished early and want extra tasks! Pulls new upcoming topics without re-scoring yesterday or double-incrementing your streak.
3. Toggle **`dry_run: true`** anytime to test without modifying Notion.

---

## 4. Reminders Setup (Calendar + GitHub Mobile)

### A. Calendar Reminder (1-Click Import)
Double-click [`study_mentor_reminder.ics`](./study_mentor_reminder.ics) in this repo (or import it into **Apple Calendar** / **Google Calendar**):
- **Daily 6:30 AM (Asia/Dhaka):** `🧠 CS Mastery HQ — Deep Hour & Daily Mentor Briefing` (with a 5-minute alert).
- **Sunday 10:15 PM (Asia/Dhaka):** `💾 CS Mastery HQ — Weekly Mentor Review`.

### B. GitHub Mobile Push Notifications (Same as Word of the Day)
After each live run, `github-actions[bot]` comments `@your-username` on a pinned issue (**`🧠 Daily AI Study Mentor Notifications`**, label `mentor-digest`) with a 1-tap link to today's Notion briefing.
1. Open the **GitHub Mobile** app → **Profile** → **Settings** → **Configure Notifications**.
2. Ensure **Direct mentions** is enabled and **Working hours** allows **6:15 AM – 7:00 AM** Dhaka time.
