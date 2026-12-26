"""Notion REST API client pinned to NOTION_API_VERSION (2022-06-28)."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from study_mentor.config import NOTION_API_VERSION, MentorConfig
from study_mentor.http_client import http_json_request
from study_mentor.schemas import (
    DailyMentorLogItem,
    FlashcardItem,
    MentorMemoryState,
    ModuleItem,
    SprintSnapshot,
    StudySessionItem,
    TopicItem,
    WeeklyExamItem,
)

BASE_URL = "https://api.notion.com/v1"


@dataclass
class DatabaseSchemaStatus:
    name: str
    db_id: str
    ok: bool
    missing_required: list[str] = field(default_factory=list)
    missing_optional: list[str] = field(default_factory=list)
    detected_types: dict[str, str] = field(default_factory=dict)
    error: str = ""


@dataclass
class SchemaCheckReport:
    ok: bool
    topics_status_type: str = "status"  # auto-detected: "status" or "select"
    databases: list[DatabaseSchemaStatus] = field(default_factory=list)


# Expected properties per database
REQUIRED_SCHEMA: dict[str, list[str]] = {
    "Topics": ["Topic", "Track", "Status", "Mastery", "Scheduled"],
    "Modules": ["Module", "Start", "End"],
    "Study Sessions": ["Logged"],
    "Flashcards": ["Front", "Back", "Box", "Last reviewed", "Topic"],
    "Weekly Exams": ["Exam", "Week of", "Status"],
    "Daily Mentor Logs": [
        "Date",
        "Daily Score",
        "Planned Points",
        "Completed Points",
        "Mode",
        "Pace Forecast",
        "Tone Mode",
    ],
    "Mentor Memory": [
        "Daily Point Cap",
        "Target End Date",
        "Current Streak",
        "Weekly Student Profile",
    ],
}

OPTIONAL_SCHEMA: dict[str, list[str]] = {
    "Topics": [
        "Block",
        "Source",
        "Done when",
        "Days overdue",
        "Effort Points",
        "Times Rescheduled",
        "Priority",
        "Blocker Note",
        "Module",
    ],
    "Modules": ["Progress bar", "Topic count", "Missed topics"],
    "Study Sessions": ["Type", "Minutes", "Focus"],
    "Flashcards": [],
    "Weekly Exams": ["Score", "Result", "Weak topics"],
    "Daily Mentor Logs": [],
    "Mentor Memory": ["Last Weekly Rollup", "Last Sprint Snapshot"],
}


class NotionClient:
    """Thin Notion REST API v2022-06-28 wrapper for CS Mastery HQ."""

    def __init__(self, token: str, api_version: str = NOTION_API_VERSION) -> None:
        self.token = token
        self.api_version = api_version
        self.topics_status_type: str = "status"
        self.topics_existing_props: set[str] = set()
        self.memory_existing_props: set[str] = set()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": self.api_version,
        }

    def get_database(self, db_id: str) -> dict[str, Any]:
        status, body = http_json_request(
            "GET",
            f"{BASE_URL}/databases/{db_id}",
            headers=self._headers(),
            timeout=30,
        )
        if status != 200:
            raise RuntimeError(
                f"Notion GET /databases/{db_id} failed (HTTP {status}): {body[:400]}"
            )
        return json.loads(body)

    def query_database(
        self,
        db_id: str,
        *,
        filter_payload: dict[str, Any] | None = None,
        sorts: list[dict[str, Any]] | None = None,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        next_cursor: str | None = None
        while True:
            payload: dict[str, Any] = {"page_size": page_size}
            if filter_payload:
                payload["filter"] = filter_payload
            if sorts:
                payload["sorts"] = sorts
            if next_cursor:
                payload["start_cursor"] = next_cursor

            status, body = http_json_request(
                "POST",
                f"{BASE_URL}/databases/{db_id}/query",
                headers=self._headers(),
                payload=payload,
                timeout=60,
            )
            if status != 200:
                raise RuntimeError(
                    f"Notion POST /databases/{db_id}/query failed (HTTP {status}): {body[:400]}"
                )
            data = json.loads(body)
            results.extend(data.get("results") or [])
            if not data.get("has_more"):
                break
            next_cursor = data.get("next_cursor")
            if not next_cursor:
                break
        return results

    def create_page(
        self,
        database_id: str,
        properties: dict[str, Any],
        children: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "parent": {"database_id": database_id},
            "properties": properties,
        }
        if children:
            payload["children"] = children[:100]
        status, body = http_json_request(
            "POST",
            f"{BASE_URL}/pages",
            headers=self._headers(),
            payload=payload,
            timeout=60,
        )
        if status != 200:
            raise RuntimeError(
                f"Notion POST /pages failed (HTTP {status}): {body[:400]}"
            )
        page = json.loads(body)
        if children and len(children) > 100:
            self.append_blocks(page["id"], children[100:])
        return page

    def update_page(
        self, page_id: str, properties: dict[str, Any]
    ) -> dict[str, Any]:
        status, body = http_json_request(
            "PATCH",
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers(),
            payload={"properties": properties},
            timeout=60,
        )
        if status != 200:
            raise RuntimeError(
                f"Notion PATCH /pages/{page_id} failed (HTTP {status}): {body[:400]}"
            )
        return json.loads(body)

    def append_blocks(self, page_id: str, blocks: list[dict[str, Any]]) -> None:
        for idx in range(0, len(blocks), 100):
            batch = blocks[idx : idx + 100]
            status, body = http_json_request(
                "PATCH",
                f"{BASE_URL}/blocks/{page_id}/children",
                headers=self._headers(),
                payload={"children": batch},
                timeout=60,
            )
            if status != 200:
                raise RuntimeError(
                    f"Notion PATCH /blocks/{page_id}/children failed (HTTP {status}): {body[:400]}"
                )

    def replace_page_children(
        self, page_id: str, blocks: list[dict[str, Any]]
    ) -> None:
        """Clear existing top-level child blocks and append new blocks (for idempotent reruns)."""
        status, body = http_json_request(
            "GET",
            f"{BASE_URL}/blocks/{page_id}/children?page_size=100",
            headers=self._headers(),
            timeout=30,
        )
        if status == 200:
            existing = json.loads(body).get("results") or []
            for blk in existing:
                blk_id = blk.get("id")
                if blk_id:
                    http_json_request(
                        "DELETE",
                        f"{BASE_URL}/blocks/{blk_id}",
                        headers=self._headers(),
                        timeout=30,
                    )
        self.append_blocks(page_id, blocks)

    def fetch_page_blocks(
        self, page_id: str, *, max_depth: int = 3
    ) -> list[dict[str, Any]]:
        """Fetch paginated child blocks recursively (for toggles, callouts, nested lists)."""
        results: list[dict[str, Any]] = []
        next_cursor: str | None = None
        while True:
            url = f"{BASE_URL}/blocks/{page_id}/children?page_size=100"
            if next_cursor:
                url += f"&start_cursor={next_cursor}"
            status, body = http_json_request(
                "GET",
                url,
                headers=self._headers(),
                timeout=30,
            )
            if status != 200:
                raise RuntimeError(
                    f"Notion GET /blocks/{page_id}/children failed (HTTP {status}): {body[:400]}"
                )
            data = json.loads(body)
            batch = data.get("results") or []
            for blk in batch:
                if max_depth > 0 and blk.get("has_children") and blk.get("id"):
                    blk["_children"] = self.fetch_page_blocks(
                        blk["id"], max_depth=max_depth - 1
                    )
                results.append(blk)
            if not data.get("has_more"):
                break
            next_cursor = data.get("next_cursor")
            if not next_cursor:
                break
        return results

    def replace_or_append_grading_section(
        self,
        page_id: str,
        blocks: list[dict[str, Any]],
        *,
        marker_heading: str = "AI Grading Report",
    ) -> None:
        """Replace only the bottom grading section from marker_heading onward, preserving user Q&A."""
        top_blocks = self.fetch_page_blocks(page_id, max_depth=0)
        marker_index: int | None = None
        target = marker_heading.strip().lower()
        for idx, blk in enumerate(top_blocks):
            if blk.get("type") in ("heading_1", "heading_2", "heading_3"):
                text = _block_plain_text(blk).strip().lower()
                if text == target:
                    marker_index = idx
                    break
        if marker_index is not None:
            for blk in top_blocks[marker_index:]:
                blk_id = blk.get("id")
                if blk_id:
                    http_json_request(
                        "DELETE",
                        f"{BASE_URL}/blocks/{blk_id}",
                        headers=self._headers(),
                        timeout=30,
                    )
        self.append_blocks(page_id, blocks)

    # -----------------------------------------------------------------------
    # Schema Validation & Auto-Detection
    # -----------------------------------------------------------------------

    def check_schema(self, config: MentorConfig) -> SchemaCheckReport:
        db_map = [
            ("Topics", config.topics_db_id),
            ("Modules", config.modules_db_id),
            ("Study Sessions", config.sessions_db_id),
            ("Flashcards", config.flashcards_db_id),
            ("Weekly Exams", config.exams_db_id),
            ("Daily Mentor Logs", config.mentor_logs_db_id),
            ("Mentor Memory", config.mentor_memory_db_id),
        ]
        statuses: list[DatabaseSchemaStatus] = []
        all_ok = True
        detected_status_type = "status"

        for name, db_id in db_map:
            if not db_id:
                all_ok = False
                statuses.append(
                    DatabaseSchemaStatus(
                        name=name,
                        db_id="",
                        ok=False,
                        error="Environment variable for this database ID is empty.",
                    )
                )
                continue

            try:
                db = self.get_database(db_id)
                props: dict[str, Any] = db.get("properties") or {}
                prop_names = set(props.keys())
                detected_types = {k: v.get("type", "") for k, v in props.items()}

                if name == "Topics":
                    self.topics_existing_props = prop_names
                    if "Status" in props:
                        stype = props["Status"].get("type", "status")
                        if stype in ("status", "select"):
                            detected_status_type = stype
                            self.topics_status_type = stype
                elif name == "Mentor Memory":
                    self.memory_existing_props = prop_names

                missing_req = [
                    req for req in REQUIRED_SCHEMA[name] if req not in prop_names
                ]
                missing_opt = [
                    opt for opt in OPTIONAL_SCHEMA[name] if opt not in prop_names
                ]
                db_ok = len(missing_req) == 0
                if not db_ok:
                    all_ok = False
                statuses.append(
                    DatabaseSchemaStatus(
                        name=name,
                        db_id=db_id,
                        ok=db_ok,
                        missing_required=missing_req,
                        missing_optional=missing_opt,
                        detected_types=detected_types,
                    )
                )
            except Exception as err:
                all_ok = False
                statuses.append(
                    DatabaseSchemaStatus(
                        name=name, db_id=db_id, ok=False, error=str(err)
                    )
                )

        return SchemaCheckReport(
            ok=all_ok,
            topics_status_type=detected_status_type,
            databases=statuses,
        )

    # -----------------------------------------------------------------------
    # Domain Readers
    # -----------------------------------------------------------------------

    def fetch_topics(self, db_id: str) -> list[TopicItem]:
        pages = self.query_database(db_id)
        topics: list[TopicItem] = []
        for idx, page in enumerate(pages):
            props = page.get("properties") or {}
            status_val = _get_status_or_select(props, "Status") or "Not started"
            topics.append(
                TopicItem(
                    id=page["id"],
                    title=_get_title(props, "Topic") or _get_any_title(props),
                    url=page.get("url", "") or "",
                    block=_get_select(props, "Block"),
                    track=_get_select(props, "Track") or "General",
                    status=status_val,
                    mastery=_get_status_or_select(props, "Mastery") or "Not started",
                    source=_get_rich_text(props, "Source") or _get_url(props, "Source"),
                    done_when=_get_rich_text(props, "Done when"),
                    scheduled=_get_date(props, "Scheduled"),
                    days_overdue=_get_number_int(props, "Days overdue", default=0),
                    effort_points=max(1, _get_number_int(props, "Effort Points", default=2)),
                    times_rescheduled=max(
                        0, _get_number_int(props, "Times Rescheduled", default=0)
                    ),
                    priority=_get_select(props, "Priority") or "Core",
                    blocker_note=_get_rich_text(props, "Blocker Note"),
                    module_id=_get_first_relation_id(props, "Module"),
                    order_index=idx,
                )
            )
        return topics

    def fetch_modules(self, db_id: str) -> list[ModuleItem]:
        pages = self.query_database(db_id)
        modules: list[ModuleItem] = []
        for page in pages:
            props = page.get("properties") or {}
            title = _get_title(props, "Module") or _get_any_title(props)
            modules.append(
                ModuleItem(
                    id=page["id"],
                    title=title,
                    url=page.get("url", "") or "",
                    topic_count=_get_number_int(props, "Topic count", default=0),
                    missed_topics=_get_number_int(props, "Missed topics", default=0),
                    start_date=_get_date(props, "Start"),
                    end_date=_get_date(props, "End"),
                    is_buffer="buffer" in title.lower(),
                )
            )
        return modules

    def fetch_recent_sessions(
        self, db_id: str, since_date: date
    ) -> list[StudySessionItem]:
        date_prop = "Logged"
        try:
            pages = self.query_database(
                db_id,
                filter_payload={
                    "property": date_prop,
                    "date": {"on_or_after": since_date.isoformat()},
                },
            )
        except RuntimeError:
            date_prop = "Date"
            pages = self.query_database(
                db_id,
                filter_payload={
                    "property": date_prop,
                    "date": {"on_or_after": since_date.isoformat()},
                },
            )
        sessions: list[StudySessionItem] = []
        for page in pages:
            props = page.get("properties") or {}
            sessions.append(
                StudySessionItem(
                    id=page["id"],
                    title=_get_any_title(props) or "Study Session",
                    session_date=_get_date(props, "Logged") or _get_date(props, "Date"),
                    block_type=_get_select(props, "Type") or _get_select(props, "Block"),
                    duration_minutes=_get_number_int(props, "Minutes", default=0)
                    or _get_number_int(props, "Duration", default=0),
                    notes=_get_rich_text(props, "Focus") or _get_rich_text(props, "Notes"),
                )
            )
        return sessions

    def fetch_flashcards(self, db_id: str) -> list[FlashcardItem]:
        pages = self.query_database(db_id)
        cards: list[FlashcardItem] = []
        for page in pages:
            props = page.get("properties") or {}
            cards.append(
                FlashcardItem(
                    id=page["id"],
                    front=_get_title(props, "Front")
                    or _get_rich_text(props, "Front")
                    or _get_any_title(props),
                    back=_get_rich_text(props, "Back"),
                    url=page.get("url", "") or "",
                    box=max(1, _get_number_int(props, "Box", default=1)),
                    last_reviewed=_get_date(props, "Last reviewed"),
                    topic_ids=_get_relation_ids(props, "Topic"),
                )
            )
        return cards

    def fetch_weekly_exams(self, db_id: str) -> list[WeeklyExamItem]:
        pages = self.query_database(db_id)
        exams: list[WeeklyExamItem] = []
        for page in pages:
            props = page.get("properties") or {}
            exams.append(
                WeeklyExamItem(
                    id=page["id"],
                    title=_get_title(props, "Exam") or _get_any_title(props),
                    url=page.get("url", "") or "",
                    week_of=_get_date(props, "Week of"),
                    status=_get_status_or_select(props, "Status") or "Not started",
                    score=_get_number_float(props, "Score"),
                    result=_get_select(props, "Result") or _get_rich_text(props, "Result"),
                    weak_topics=_get_multi_select_or_text(props, "Weak topics"),
                )
            )
        return exams

    def fetch_recent_mentor_logs(
        self, db_id: str, since_date: date
    ) -> list[DailyMentorLogItem]:
        pages = self.query_database(
            db_id,
            filter_payload={
                "property": "Date",
                "date": {"on_or_after": since_date.isoformat()},
            },
            sorts=[{"property": "Date", "direction": "descending"}],
        )
        return [_parse_mentor_log(page) for page in pages]

    def find_mentor_log_for_date(
        self, db_id: str, target_date: date
    ) -> DailyMentorLogItem | None:
        pages = self.query_database(
            db_id,
            filter_payload={
                "property": "Date",
                "date": {"equals": target_date.isoformat()},
            },
        )
        if not pages:
            return None
        return _parse_mentor_log(pages[0])

    def fetch_mentor_memory(self, db_id: str) -> MentorMemoryState:
        pages = self.query_database(db_id, page_size=5)
        if not pages:
            return MentorMemoryState()
        page = pages[0]
        props = page.get("properties") or {}
        raw_snapshot = _get_rich_text(props, "Last Sprint Snapshot")
        snapshot: SprintSnapshot | None = None
        if raw_snapshot:
            try:
                snapshot = SprintSnapshot.model_validate_json(raw_snapshot)
            except Exception as err:
                print(
                    f"[Notion] Warning: could not parse Last Sprint Snapshot: {err}",
                    file=sys.stderr,
                )

        return MentorMemoryState(
            page_id=page["id"],
            daily_point_cap=max(1, _get_number_int(props, "Daily Point Cap", default=6)),
            target_end_date=_get_date(props, "Target End Date"),
            current_streak=max(0, _get_number_int(props, "Current Streak", default=0)),
            weekly_student_profile=_get_rich_text(props, "Weekly Student Profile"),
            last_weekly_rollup=_get_date(props, "Last Weekly Rollup"),
            last_sprint_snapshot=snapshot,
        )

    # -----------------------------------------------------------------------
    # Domain Writers
    # -----------------------------------------------------------------------

    def update_topic_schedule(
        self,
        topic_id: str,
        *,
        scheduled_date: date | None = None,
        block_type: str | None = None,
        times_rescheduled: int | None = None,
    ) -> None:
        props: dict[str, Any] = {}
        if scheduled_date is not None:
            props["Scheduled"] = {"date": {"start": scheduled_date.isoformat()}}
        if block_type is not None and (
            not self.topics_existing_props or "Block" in self.topics_existing_props
        ):
            props["Block"] = {"select": {"name": block_type}}
        if times_rescheduled is not None and (
            not self.topics_existing_props
            or "Times Rescheduled" in self.topics_existing_props
        ):
            props["Times Rescheduled"] = {"number": times_rescheduled}
        if props:
            self.update_page(topic_id, props)

    def upsert_daily_mentor_log(
        self,
        db_id: str,
        *,
        existing_log_id: str | None,
        title: str,
        log_date: date,
        daily_score: int,
        planned_points: int,
        completed_points: int,
        mode: str,
        pace_forecast: str,
        tone_mode: str,
        blocks: list[dict[str, Any]],
    ) -> str:
        props: dict[str, Any] = {
            "Name": {"title": [{"text": {"content": title[:200]}}]},
            "Date": {"date": {"start": log_date.isoformat()}},
            "Daily Score": {"number": daily_score},
            "Planned Points": {"number": planned_points},
            "Completed Points": {"number": completed_points},
            "Mode": {"select": {"name": mode}},
            "Pace Forecast": {
                "rich_text": [{"text": {"content": pace_forecast[:2000]}}]
            },
            "Tone Mode": {"select": {"name": tone_mode}},
        }
        if existing_log_id:
            self.update_page(existing_log_id, props)
            self.replace_page_children(existing_log_id, blocks)
            return existing_log_id
        page = self.create_page(db_id, props, children=blocks)
        return page["id"]

    def save_mentor_memory(
        self,
        db_id: str,
        memory: MentorMemoryState,
        *,
        current_streak: int | None = None,
        snapshot: SprintSnapshot | None = None,
        weekly_profile: str | None = None,
        last_weekly_rollup: date | None = None,
    ) -> str:
        props: dict[str, Any] = {}
        if current_streak is not None:
            props["Current Streak"] = {"number": current_streak}
        if snapshot is not None and (
            not self.memory_existing_props
            or "Last Sprint Snapshot" in self.memory_existing_props
        ):
            props["Last Sprint Snapshot"] = {
                "rich_text": [
                    {"text": {"content": snapshot.model_dump_json()[:2000]}}
                ]
            }
        if weekly_profile is not None:
            props["Weekly Student Profile"] = {
                "rich_text": [{"text": {"content": weekly_profile[:2000]}}]
            }
        if last_weekly_rollup is not None and (
            not self.memory_existing_props
            or "Last Weekly Rollup" in self.memory_existing_props
        ):
            props["Last Weekly Rollup"] = {
                "date": {"start": last_weekly_rollup.isoformat()}
            }

        if memory.page_id:
            if props:
                self.update_page(memory.page_id, props)
            return memory.page_id

        props.setdefault(
            "Name", {"title": [{"text": {"content": "CS Mastery HQ Memory"}}]}
        )
        props.setdefault("Daily Point Cap", {"number": memory.daily_point_cap})
        page = self.create_page(db_id, props)
        return page["id"]

    def update_weekly_exam_grade(
        self,
        db_id: str,
        page_id: str,
        *,
        score: float,
        result: str,
        weak_topics: list[str],
    ) -> None:
        """Update Score, Result, and Weak topics on a Weekly Exams row matching existing DB property types."""
        db_schema = self.get_database(db_id).get("properties") or {}
        props: dict[str, Any] = {}

        score_prop = db_schema.get("Score") or {}
        if score_prop.get("type") == "number":
            props["Score"] = {"number": score}

        result_prop = db_schema.get("Result") or {}
        if result_prop.get("type") == "select":
            props["Result"] = {"select": {"name": result}}
        elif result_prop.get("type") == "rich_text":
            props["Result"] = {
                "rich_text": [{"text": {"content": result[:2000]}}]
            }

        weak_prop = db_schema.get("Weak topics") or {}
        if weak_topics:
            cleaned = [w.strip()[:100] for w in weak_topics if w.strip()][:10]
            if weak_prop.get("type") == "multi_select":
                props["Weak topics"] = {
                    "multi_select": [{"name": w} for w in cleaned]
                }
            elif weak_prop.get("type") == "rich_text":
                props["Weak topics"] = {
                    "rich_text": [{"text": {"content": ", ".join(cleaned)[:2000]}}]
                }

        if props:
            self.update_page(page_id, props)


# ---------------------------------------------------------------------------
# Notion Property Extraction Helpers
# ---------------------------------------------------------------------------


def _parse_mentor_log(page: dict[str, Any]) -> DailyMentorLogItem:
    props = page.get("properties") or {}
    return DailyMentorLogItem(
        id=page["id"],
        title=_get_any_title(props) or "Daily Mentor Log",
        log_date=_get_date(props, "Date"),
        daily_score=_get_number_int(props, "Daily Score", default=0),
        planned_points=_get_number_int(props, "Planned Points", default=0),
        completed_points=_get_number_int(props, "Completed Points", default=0),
        mode=_get_select(props, "Mode") or "Normal",
        pace_forecast=_get_rich_text(props, "Pace Forecast"),
        tone_mode=_get_select(props, "Tone Mode") or "Strategist",
    )


def _get_title(props: dict[str, Any], name: str) -> str:
    prop = props.get(name) or {}
    if prop.get("type") == "title":
        return "".join(t.get("plain_text", "") for t in (prop.get("title") or [])).strip()
    return ""


def _get_any_title(props: dict[str, Any]) -> str:
    for prop in props.values():
        if isinstance(prop, dict) and prop.get("type") == "title":
            return "".join(
                t.get("plain_text", "") for t in (prop.get("title") or [])
            ).strip()
    return ""


def _get_rich_text(props: dict[str, Any], name: str) -> str:
    prop = props.get(name) or {}
    if prop.get("type") == "rich_text":
        return "".join(
            t.get("plain_text", "") for t in (prop.get("rich_text") or [])
        ).strip()
    return ""


def _get_url(props: dict[str, Any], name: str) -> str:
    prop = props.get(name) or {}
    if prop.get("type") == "url":
        return (prop.get("url") or "").strip()
    return ""


def _get_select(props: dict[str, Any], name: str) -> str:
    prop = props.get(name) or {}
    if prop.get("type") == "select":
        sel = prop.get("select")
        return (sel.get("name") or "").strip() if sel else ""
    return ""


def _get_status_or_select(props: dict[str, Any], name: str) -> str:
    prop = props.get(name) or {}
    ptype = prop.get("type")
    if ptype == "status":
        st = prop.get("status")
        return (st.get("name") or "").strip() if st else ""
    if ptype == "select":
        sel = prop.get("select")
        return (sel.get("name") or "").strip() if sel else ""
    return ""


def _get_date(props: dict[str, Any], name: str) -> date | None:
    prop = props.get(name) or {}
    if prop.get("type") == "date":
        d = prop.get("date")
        if d and d.get("start"):
            try:
                return date.fromisoformat(d["start"][:10])
            except ValueError:
                return None
    return None


def _get_number_float(props: dict[str, Any], name: str) -> float | None:
    prop = props.get(name) or {}
    ptype = prop.get("type")
    if ptype == "number":
        val = prop.get("number")
        return float(val) if val is not None else None
    if ptype == "formula":
        f = prop.get("formula") or {}
        if f.get("type") == "number" and f.get("number") is not None:
            return float(f["number"])
    return None


def _get_number_int(props: dict[str, Any], name: str, default: int = 0) -> int:
    val = _get_number_float(props, name)
    return int(round(val)) if val is not None else default


def _get_relation_ids(props: dict[str, Any], name: str) -> list[str]:
    prop = props.get(name) or {}
    if prop.get("type") == "relation":
        return [r["id"] for r in (prop.get("relation") or []) if "id" in r]
    return []


def _get_first_relation_id(props: dict[str, Any], name: str) -> str | None:
    ids = _get_relation_ids(props, name)
    return ids[0] if ids else None


def _get_multi_select_or_text(props: dict[str, Any], name: str) -> list[str]:
    prop = props.get(name) or {}
    ptype = prop.get("type")
    if ptype == "multi_select":
        return [
            item["name"].strip()
            for item in (prop.get("multi_select") or [])
            if item.get("name")
        ]
    if ptype == "rich_text":
        text = _get_rich_text(props, name)
        return [part.strip() for part in text.split(",") if part.strip()]
    return []


def _block_plain_text(block: dict[str, Any]) -> str:
    btype = block.get("type", "")
    data = block.get(btype) or {}
    rich = data.get("rich_text") or []
    return "".join(part.get("plain_text", "") for part in rich).strip()


def extract_blocks_text(
    blocks: list[dict[str, Any]],
    *,
    stop_at_heading: str = "AI Grading Report",
    _indent: int = 0,
) -> str:
    """Flatten Notion blocks (including nested _children) into readable Markdown-like text."""
    lines: list[str] = []
    prefix = "  " * _indent
    stop_target = stop_at_heading.strip().lower() if stop_at_heading else ""

    for blk in blocks:
        btype = blk.get("type", "")
        text = _block_plain_text(blk)

        if (
            _indent == 0
            and stop_target
            and btype in ("heading_1", "heading_2", "heading_3")
            and text.strip().lower() == stop_target
        ):
            break

        if btype == "heading_1" and text:
            lines.append(f"{prefix}# {text}")
        elif btype == "heading_2" and text:
            lines.append(f"{prefix}## {text}")
        elif btype == "heading_3" and text:
            lines.append(f"{prefix}### {text}")
        elif btype == "to_do":
            checked = bool((blk.get("to_do") or {}).get("checked"))
            box = "[x]" if checked else "[ ]"
            lines.append(f"{prefix}- {box} {text}")
        elif btype == "bulleted_list_item":
            lines.append(f"{prefix}- {text}")
        elif btype == "numbered_list_item":
            lines.append(f"{prefix}1. {text}")
        elif btype == "quote" and text:
            lines.append(f"{prefix}> {text}")
        elif btype == "callout" and text:
            lines.append(f"{prefix}[Callout] {text}")
        elif btype == "toggle" and text:
            lines.append(f"{prefix}[Toggle] {text}")
        elif btype == "code" and text:
            lang = (blk.get("code") or {}).get("language", "")
            lines.append(f"{prefix}```{lang}\n{text}\n```")
        elif btype == "divider":
            lines.append(f"{prefix}---")
        elif text:
            lines.append(f"{prefix}{text}")

        children = blk.get("_children") or []
        if children:
            child_text = extract_blocks_text(
                children, stop_at_heading="", _indent=_indent + 1
            )
            if child_text:
                lines.append(child_text)

    return "\n".join(lines).strip()

