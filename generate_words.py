#!/usr/bin/env python3
"""Daily Notion Word-of-the-Day generator for Office, Presentation & Engineering English.

Generates 10 non-repeating English words/phrases tailored for a Bangla-speaking
software engineer (ERP / .NET) working with international clients, inserts them near
the top of the target Notion page (right after the intro and top divider), and
persists used words and the day counter.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


def http_json_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any] | None = None,
    timeout: int = 60,
) -> tuple[int, str]:
    """Perform an HTTPS JSON request using Python's built-in urllib and return (status_code, body_text)."""
    body_bytes = (
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if payload is not None
        else None
    )
    req_headers = dict(headers)
    if body_bytes is not None:
        req_headers.setdefault("Content-Type", "application/json; charset=utf-8")
    req = urllib.request.Request(
        url, data=body_bytes, headers=req_headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", errors="replace")
        return err.code, err_body
    except (TimeoutError, urllib.error.URLError) as err:
        return 504, f"Request timeout or connection error: {err}"

BASE_DIR = Path(__file__).resolve().parent
WORDS_USED_FILE = BASE_DIR / "words_used.json"
DAY_COUNTER_FILE = BASE_DIR / "day_counter.json"

DEFAULT_NOTION_PAGE_ID = "43c5dbb3af6681af883ac13c433623f6"
DEFAULT_GEMINI_MODEL = "gemini-flash-lite-latest"
FALLBACK_GEMINI_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
]
DHAKA_TZ = ZoneInfo("Asia/Dhaka")
MAX_GENERATION_ATTEMPTS = 3

CATEGORY_LABELS = {
    "office_meeting": "Office & Meeting",
    "presentation_client": "Presentation & Client Call",
    "engineering_technical": "Engineering & Technical",
}
EXPECTED_CATEGORY_COUNTS = {
    "office_meeting": 4,
    "presentation_client": 3,
    "engineering_technical": 3,
}


def normalize_word(text: str) -> str:
    """Normalize a word or phrase for case/punctuation-insensitive comparison."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def load_words_used(path: Path = WORDS_USED_FILE) -> list[str]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
        raise ValueError(f"{path} must contain a JSON array of strings.")
    return data


def load_day_counter(path: Path = DAY_COUNTER_FILE) -> dict[str, Any]:
    if not path.exists():
        return {"next_day": 11, "last_run_date": None}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("next_day"), int):
        raise ValueError(f"{path} must contain a JSON object with integer 'next_day'.")
    return data


def save_state(
    words_used: list[str],
    next_day: int,
    run_date: str,
    words_path: Path = WORDS_USED_FILE,
    counter_path: Path = DAY_COUNTER_FILE,
) -> None:
    words_path.write_text(
        json.dumps(words_used, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    counter_path.write_text(
        json.dumps(
            {"next_day": next_day, "last_run_date": run_date},
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def build_prompt(words_used: list[str], feedback: str | None = None) -> str:
    used_list_str = json.dumps(words_used, ensure_ascii=False)
    prompt = f"""You are an expert English communication coach helping a software developer (ERP, .NET, backend & enterprise systems) whose first language is Bangla.
Their goal is to speak naturally, clearly, and confidently in office meetings, client calls, technical presentations, and university/academic discussions with native American and British English speakers.

Generate EXACTLY 10 high-value, natural English words or phrases that native American/British professionals frequently use in real workplaces and engineering discussions.

STRICT DAILY MIX (must total 10 items):
- Exactly 4 items with category "office_meeting": high-frequency general office, workplace, project management, or meeting words/idioms.
- Exactly 3 items with category "presentation_client": practical multi-word phrases used in presentations or foreign client calls (for example: "To put that into perspective", "Moving on to", "Could you elaborate on", "At a high level").
- Exactly 3 items with category "engineering_technical": words/terms native engineers and architects frequently use in software engineering, ERP, .NET, system design, debugging, or code review discussions.

MUST-USE MARKER:
- Mark EXACTLY 3 of the 10 items with "must_use_today": true (choose 3 versatile ones the developer can actively say in today's standup, meeting, or client call). Set "must_use_today": false on the remaining 7 items.

FIELDS REQUIRED FOR EACH ITEM:
1. "word": The English word or phrase (natural capitalization, e.g. "Throughput" or "Could you elaborate on").
2. "category": Must be one of "office_meeting", "presentation_client", or "engineering_technical".
3. "must_use_today": Boolean (true for exactly 3 items, false for 7 items).
4. "bangla_meaning": Accurate, natural Bangla meaning written in Bengali script (বাংলা) — include natural conversational sense, not stiff word-for-word machine translation.
5. "example": One realistic, natural sentence a developer/presenter would actually say in an office meeting, foreign client call, ERP/.NET architecture discussion, presentation, or university seminar.
6. "story": A short 2 to 3 line memory story in simple, vivid English (office/life mini-scene) that makes the word/phrase unforgettable.

NO REPEATS ALLOWED:
Never repeat or closely overlap with any word or phrase in this already-used list:
{used_list_str}

Return ONLY valid JSON matching this exact top-level structure (no markdown fences, no extra commentary):
{{
  "words": [
    {{
      "word": "...",
      "category": "office_meeting",
      "must_use_today": true,
      "bangla_meaning": "...",
      "example": "...",
      "story": "..."
    }}
  ]
}}"""
    if feedback:
        prompt += (
            f"\n\nIMPORTANT CORRECTION FROM PREVIOUS ATTEMPT:\n{feedback}\n"
            "Fix this exact issue while keeping all other constraints satisfied."
        )
    return prompt


def extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def validate_generated_words(
    payload: dict[str, Any], words_used: list[str]
) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("words"), list):
        raise ValueError("JSON root must be an object containing a 'words' list.")

    items = payload["words"]
    if len(items) != 10:
        raise ValueError(f"Expected exactly 10 words, got {len(items)}.")

    used_norm_map = {normalize_word(w): w for w in words_used if normalize_word(w)}
    seen_batch: dict[str, str] = {}
    category_counts = {k: 0 for k in EXPECTED_CATEGORY_COUNTS}
    must_use_count = 0
    has_bangla_re = re.compile(r"[\u0980-\u09FF]")

    validated: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Item #{idx} is not a JSON object.")

        word = str(item.get("word", "")).strip()
        category = str(item.get("category", "")).strip()
        must_use = item.get("must_use_today")
        bangla = str(item.get("bangla_meaning", "")).strip()
        example = str(item.get("example", "")).strip()
        story = str(item.get("story", "")).strip()

        if not word:
            raise ValueError(f"Item #{idx} has an empty 'word'.")
        if category not in EXPECTED_CATEGORY_COUNTS:
            raise ValueError(
                f"Item #{idx} ('{word}') has invalid category '{category}'. "
                f"Expected one of {list(EXPECTED_CATEGORY_COUNTS)}."
            )
        if not isinstance(must_use, bool):
            raise ValueError(
                f"Item #{idx} ('{word}') must have boolean 'must_use_today'."
            )
        if not bangla or not has_bangla_re.search(bangla):
            raise ValueError(
                f"Item #{idx} ('{word}') must include 'bangla_meaning' in Bengali script."
            )
        if not example:
            raise ValueError(f"Item #{idx} ('{word}') has an empty 'example'.")
        if not story:
            raise ValueError(f"Item #{idx} ('{word}') has an empty 'story'.")

        norm = normalize_word(word)
        if not norm:
            raise ValueError(f"Item #{idx} ('{word}') normalized to empty string.")
        if norm in seen_batch:
            raise ValueError(
                f"Duplicate word inside generated batch: '{word}' collides with '{seen_batch[norm]}'."
            )
        if norm in used_norm_map:
            raise ValueError(
                f"Word '{word}' was already used previously ('{used_norm_map[norm]}'). Choose a brand-new word/phrase."
            )
        # Also block multi-word phrases that merely wrap an already-used multi-word phrase
        # (e.g. "Let me walk you through" when "Walk you through" is already in words_used.json).
        for prev_norm, prev_orig in used_norm_map.items():
            if " " in prev_norm and len(prev_norm) >= 10:
                if f" {prev_norm} " in f" {norm} ":
                    raise ValueError(
                        f"Phrase '{word}' overlaps too closely with previously used phrase '{prev_orig}'."
                    )

        seen_batch[norm] = word
        category_counts[category] += 1
        if must_use:
            must_use_count += 1

        validated.append(
            {
                "word": word,
                "category": category,
                "must_use_today": must_use,
                "bangla_meaning": bangla,
                "example": example,
                "story": story,
            }
        )

    if category_counts != EXPECTED_CATEGORY_COUNTS:
        raise ValueError(
            f"Category mix mismatch: got {category_counts}, expected {EXPECTED_CATEGORY_COUNTS}."
        )
    if must_use_count != 3:
        raise ValueError(
            f"Expected exactly 3 items with 'must_use_today': true, got {must_use_count}."
        )

    return validated


def _call_single_gemini_model(prompt: str, api_key: str, model: str) -> tuple[int, str]:
    """Call a single Gemini model via native endpoint or OpenAI-compatible Bearer endpoint."""
    native_url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    )
    status, body = http_json_request(
        "POST",
        native_url,
        headers={"x-goog-api-key": api_key},
        payload={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "responseMimeType": "application/json",
            },
        },
        timeout=60,
    )
    if status == 200:
        data = json.loads(body)
        candidates = data.get("candidates") or []
        if candidates:
            parts = candidates[0].get("content", {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts).strip()
            if text:
                return 200, text

    if status in (400, 401, 403):
        openai_url = (
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        )
        oa_status, oa_body = http_json_request(
            "POST",
            openai_url,
            headers={"Authorization": f"Bearer {api_key}"},
            payload={
                "model": model,
                "temperature": 0.7,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": "You output only valid JSON objects matching the requested schema.",
                    },
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=60,
        )
        if oa_status == 200:
            oa_data = json.loads(oa_body)
            return 200, oa_data["choices"][0]["message"]["content"].strip()
        return oa_status, oa_body

    return status, body


def call_gemini_json(prompt: str, api_key: str, model: str) -> str:
    """Call Gemini API with automatic fallback across active Flash models on 404/429/503."""
    candidate_models = [model] + [m for m in FALLBACK_GEMINI_MODELS if m != model]
    last_status = 0
    last_body = ""
    for candidate in candidate_models:
        status, body_or_text = _call_single_gemini_model(prompt, api_key, candidate)
        if status == 200:
            if candidate != model:
                print(f"[Gemini] Used fallback model '{candidate}'.")
            return body_or_text
        last_status, last_body = status, body_or_text
        if status in (404, 429, 500, 502, 503, 504):
            print(
                f"[Gemini] Model '{candidate}' unavailable (HTTP {status}); trying next fallback...",
                file=sys.stderr,
            )
            continue
        break

    raise RuntimeError(f"Gemini API error (HTTP {last_status}): {last_body[:400]}")


def generate_daily_words(
    words_used: list[str], api_key: str, model: str = DEFAULT_GEMINI_MODEL
) -> list[dict[str, Any]]:
    feedback: str | None = None
    last_error: Exception | None = None

    for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
        print(f"[Gemini] Generating 10 words (attempt {attempt}/{MAX_GENERATION_ATTEMPTS}, model={model})...")
        prompt = build_prompt(words_used, feedback=feedback)
        try:
            raw_text = call_gemini_json(prompt=prompt, api_key=api_key, model=model)
            parsed = extract_json_object(raw_text)
            validated = validate_generated_words(parsed, words_used)
            print("[Gemini] Validation passed: 10 unique words (4 office, 3 presentation, 3 engineering; 3 must-use).")
            return validated
        except (json.JSONDecodeError, KeyError, ValueError) as err:
            last_error = err
            feedback = str(err)
            print(f"[Gemini] Validation error on attempt {attempt}: {err}", file=sys.stderr)

    raise RuntimeError(
        f"Failed to generate valid non-duplicate words after {MAX_GENERATION_ATTEMPTS} attempts: {last_error}"
    )


def rich_text_chunk(
    content: str,
    *,
    bold: bool = False,
    italic: bool = False,
    color: str = "default",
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


def build_notion_blocks(
    day_number: int, run_date: str, words: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Build Notion block children matching the page's clean compact style (23 blocks/day)."""
    must_use_words = [w["word"] for w in words if w["must_use_today"]]

    blocks: list[dict[str, Any]] = [
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {
                "rich_text": [
                    rich_text_chunk(f"Day {day_number} ({run_date}): 10 words")
                ]
            },
        },
        {
            "object": "block",
            "type": "callout",
            "callout": {
                "icon": {"type": "emoji", "emoji": "🎯"},
                "color": "yellow_background",
                "rich_text": [
                    rich_text_chunk("Must use today: ", bold=True),
                    rich_text_chunk(", ".join(must_use_words)),
                ],
            },
        },
    ]

    for idx, item in enumerate(words, start=1):
        cat_label = CATEGORY_LABELS[item["category"]]
        heading_parts = [rich_text_chunk(f"{idx}. {item['word']}")]
        if item["must_use_today"]:
            heading_parts.append(
                rich_text_chunk("  •  🔥 Must use today", bold=True, color="orange")
            )
        heading_parts.append(
            rich_text_chunk(f"  [{cat_label}]", italic=True, color="gray")
        )

        blocks.append(
            {
                "object": "block",
                "type": "heading_3",
                "heading_3": {"rich_text": heading_parts},
            }
        )
        blocks.append(
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [
                        rich_text_chunk("Meaning (Bangla):", bold=True),
                        rich_text_chunk(f" {item['bangla_meaning']}\n"),
                        rich_text_chunk("Example:", bold=True),
                        rich_text_chunk(f" {item['example']}\n"),
                        rich_text_chunk("Story:", bold=True),
                        rich_text_chunk(f" {item['story']}"),
                    ]
                },
            }
        )

    blocks.append({"object": "block", "type": "divider", "divider": {}})
    return blocks


def get_block_plain_text(block: dict[str, Any]) -> str:
    btype = block.get("type", "")
    payload = block.get(btype) or {}
    rich = payload.get("rich_text") or []
    return "".join(part.get("plain_text", "") for part in rich).strip()


def find_top_insertion_anchor(
    notion_token: str, page_id: str
) -> tuple[str | None, str]:
    """Inspect top-level blocks of the Notion page and find the block ID right after the intro & divider."""
    url = f"https://api.notion.com/v1/blocks/{page_id}/children?page_size=50"
    status, body = http_json_request(
        "GET",
        url,
        headers={
            "Authorization": f"Bearer {notion_token}",
            "Notion-Version": "2022-06-28",
        },
        timeout=30,
    )
    if status != 200:
        raise RuntimeError(
            f"Failed to read Notion page {page_id} (HTTP {status}): {body[:400]}"
        )

    results = json.loads(body).get("results") or []
    if not results:
        return None, "page is currently empty"

    # Look for the top divider right after the intro (before the first "Day N..." section).
    last_intro_block_id: str | None = None
    for block in results[:10]:
        btype = block.get("type", "")
        text = get_block_plain_text(block)
        if btype == "divider":
            return block["id"], "after top divider"
        if re.match(r"^day\s+\d+\b", text, flags=re.IGNORECASE):
            # Reached a Day heading before seeing a divider; insert after the last intro block if present.
            if last_intro_block_id:
                return last_intro_block_id, "after intro block"
            break
        last_intro_block_id = block["id"]

    # Fallback: if a divider exists anywhere in the first 5 blocks, use the first one.
    for block in results[:5]:
        if block.get("type") == "divider":
            return block["id"], "after first divider"

    return None, "no intro/divider anchor found"


def insert_blocks_into_notion(
    notion_token: str,
    page_id: str,
    blocks: list[dict[str, Any]],
    after_block_id: str | None,
) -> str:
    """Insert blocks into Notion using 'after' (with automatic fallback to 'position' or end-of-page)."""
    url = f"https://api.notion.com/v1/blocks/{page_id}/children"

    if after_block_id:
        # Attempt 1: Notion-Version 2022-06-28 with "after" parameter as requested.
        status, _ = http_json_request(
            "PATCH",
            url,
            headers={
                "Authorization": f"Bearer {notion_token}",
                "Notion-Version": "2022-06-28",
            },
            payload={"children": blocks, "after": after_block_id},
            timeout=60,
        )
        if status == 200:
            return f"Inserted near top using 'after' block {after_block_id}."

        print(
            f"[Notion] 'after' parameter on 2022-06-28 returned HTTP {status}; trying 2026-03-11 'position.after_block'...",
            file=sys.stderr,
        )
        # Attempt 2: Notion-Version 2026-03-11 position.after_block
        status_pos, _ = http_json_request(
            "PATCH",
            url,
            headers={
                "Authorization": f"Bearer {notion_token}",
                "Notion-Version": "2026-03-11",
            },
            payload={
                "children": blocks,
                "position": {
                    "type": "after_block",
                    "after_block": {"id": after_block_id},
                },
            },
            timeout=60,
        )
        if status_pos == 200:
            return f"Inserted near top using 'position.after_block' ({after_block_id})."

        print(
            f"[Notion] Top-insertion returned HTTP {status_pos}; falling back to appending at the end of the page.",
            file=sys.stderr,
        )

    # Fallback: append at the end of the page.
    status_end, body_end = http_json_request(
        "PATCH",
        url,
        headers={
            "Authorization": f"Bearer {notion_token}",
            "Notion-Version": "2022-06-28",
        },
        payload={"children": blocks},
        timeout=60,
    )
    if status_end != 200:
        raise RuntimeError(
            f"Failed to append blocks to Notion page (HTTP {status_end}): {body_end[:400]}"
        )
    return "Appended at the end of the Notion page (top-insertion anchor was unavailable)."


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate 10 new Office & Engineering English words and publish to Notion."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate and validate words without writing to Notion or updating JSON state files.",
    )
    parser.add_argument(
        "--page-id",
        default=os.environ.get("NOTION_PAGE_ID", DEFAULT_NOTION_PAGE_ID),
        help="Target Notion Page ID.",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        help="Gemini model ID (default: gemini-2.5-flash).",
    )
    parser.add_argument(
        "--summary-file",
        default="",
        help="Optional path to write a JSON summary of this run for notifications.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    gemini_key = (
        os.environ.get("GEMINI_FREE_API_KEY", "").strip()
        or os.environ.get("GEMINI_API_KEY", "").strip()
    )
    notion_token = os.environ.get("NOTION_TOKEN", "").strip()

    if not gemini_key:
        print(
            "ERROR: GEMINI_API_KEY (or GEMINI_FREE_API_KEY) environment variable is not set.",
            file=sys.stderr,
        )
        return 1
    if not args.dry_run and not notion_token:
        print("ERROR: NOTION_TOKEN environment variable is not set.", file=sys.stderr)
        return 1

    words_used = load_words_used()
    counter = load_day_counter()
    day_number = counter["next_day"]
    run_date = datetime.now(DHAKA_TZ).strftime("%Y-%m-%d")

    print(
        f"Preparing Day {day_number} ({run_date}) | {len(words_used)} previously used words loaded."
    )

    # Check Notion access BEFORE calling Gemini (unless --dry-run) so we fail fast on permissions.
    anchor_id: str | None = None
    if not args.dry_run:
        anchor_id, anchor_desc = find_top_insertion_anchor(
            notion_token=notion_token, page_id=args.page_id
        )
        print(f"[Notion] Page verified ({anchor_desc}, anchor={anchor_id}).")

    daily_words = generate_daily_words(
        words_used=words_used, api_key=gemini_key, model=args.model
    )
    blocks = build_notion_blocks(
        day_number=day_number, run_date=run_date, words=daily_words
    )

    if args.dry_run:
        print(json.dumps({"day": day_number, "date": run_date, "words": daily_words}, indent=2, ensure_ascii=False))
        print(f"[Dry Run] Built {len(blocks)} Notion blocks; skipped Notion update and state save.")
    else:
        placement_msg = insert_blocks_into_notion(
            notion_token=notion_token,
            page_id=args.page_id,
            blocks=blocks,
            after_block_id=anchor_id,
        )
        print(f"[Notion] {placement_msg}")

        updated_words_used = words_used + [w["word"] for w in daily_words]
        save_state(
            words_used=updated_words_used,
            next_day=day_number + 1,
            run_date=run_date,
        )
        print(
            f"[State] Saved Day {day_number} ({len(updated_words_used)} total words in words_used.json; next_day={day_number + 1})."
        )

    if args.summary_file:
        must_use_words = [w["word"] for w in daily_words if w["must_use_today"]]
        summary_payload = {
            "day": day_number,
            "date": run_date,
            "dry_run": bool(args.dry_run),
            "must_use_today": must_use_words,
            "all_words": [w["word"] for w in daily_words],
            "notion_url": f"https://www.notion.so/{args.page_id.replace('-', '')}",
        }
        Path(args.summary_file).write_text(
            json.dumps(summary_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"[Summary] Wrote run summary to {args.summary_file}.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
