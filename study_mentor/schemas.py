"""Pydantic v2 domain models and strict AI Mentor JSON contracts."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Notion Domain Models
# ---------------------------------------------------------------------------


class TopicItem(BaseModel):
    id: str
    title: str
    url: str = ""
    block: str = ""
    track: str = "General"
    status: str = "Not started"
    mastery: str = "Not started"
    source: str = ""
    done_when: str = ""
    scheduled: date | None = None
    days_overdue: int = 0
    effort_points: int = Field(default=2, ge=1, le=10)
    times_rescheduled: int = Field(default=0, ge=0)
    priority: str = "Core"
    blocker_note: str = ""
    module_id: str | None = None
    order_index: int = 0


class ModuleItem(BaseModel):
    id: str
    title: str
    url: str = ""
    topic_count: int = 0
    missed_topics: int = 0
    start_date: date | None = None
    end_date: date | None = None
    is_buffer: bool = False


class StudySessionItem(BaseModel):
    id: str
    title: str
    session_date: date | None = None
    block_type: str = ""
    duration_minutes: int = 0
    notes: str = ""


class FlashcardItem(BaseModel):
    id: str
    front: str
    back: str
    url: str = ""
    box: int = Field(default=1, ge=1)
    last_reviewed: date | None = None
    topic_ids: list[str] = Field(default_factory=list)


class WeeklyExamItem(BaseModel):
    id: str
    title: str
    url: str = ""
    week_of: date | None = None
    status: str = "Not started"
    score: float | None = None
    result: str = ""
    weak_topics: list[str] = Field(default_factory=list)


class DailyMentorLogItem(BaseModel):
    id: str
    title: str
    log_date: date | None = None
    daily_score: int = 0
    planned_points: int = 0
    completed_points: int = 0
    mode: str = "Normal"
    pace_forecast: str = ""
    tone_mode: str = "Strategist"


class SprintSnapshotTopic(BaseModel):
    id: str
    title: str = ""
    mastery: str = "Not started"
    block_type: str = "Supporting"
    effort_points: int = 2


class SprintSnapshot(BaseModel):
    date: str
    mode: str = "Normal"
    planned_points: int = 0
    topics: list[SprintSnapshotTopic] = Field(default_factory=list)


class MentorMemoryState(BaseModel):
    page_id: str | None = None
    daily_point_cap: int = 6
    target_end_date: date | None = None
    current_streak: int = 0
    weekly_student_profile: str = ""
    last_weekly_rollup: date | None = None
    last_sprint_snapshot: SprintSnapshot | None = None


# ---------------------------------------------------------------------------
# Deterministic Engine Outputs
# ---------------------------------------------------------------------------


class ScoreBreakdown(BaseModel):
    daily_score: int = Field(ge=0, le=100)
    execution_pts: int = Field(ge=0, le=60)
    deep_hour_mastery_pts: int = Field(ge=0, le=20)
    retention_consistency_pts: int = Field(ge=0, le=20)
    planned_points: int = 0
    completed_points: int = 0
    bonus_points: int = 0
    deep_hour_completed: bool = False
    mastery_advanced_count: int = 0


class PaceForecast(BaseModel):
    days_delta: int  # positive = ahead, negative = behind, 0 = on pace
    status_label: Literal["Ahead", "On Pace", "Behind"]
    summary_text: str
    remaining_core_points: int
    rolling_7d_velocity: float
    active_module_name: str = ""


# ---------------------------------------------------------------------------
# AI Mentor Strict JSON Contracts
# ---------------------------------------------------------------------------


class SelectedTopic(BaseModel):
    topic_id: str
    title: str
    block_type: Literal["Deep hour", "Supporting"]
    effort_points: int = Field(ge=1, le=6)
    reason: str


class RescheduleDecision(BaseModel):
    topic_id: str
    new_scheduled_date: str  # YYYY-MM-DD
    reason: str

    @field_validator("new_scheduled_date")
    @classmethod
    def validate_iso_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


class MentorIntervention(BaseModel):
    topic_id: str
    title: str
    times_rescheduled: int = Field(ge=3)
    diagnosis: str
    micro_task_15m: str


class RecallQuestion(BaseModel):
    topic: str
    question: str
    hint: str


class MentorPlanResponse(BaseModel):
    tone_mode: Literal["Hype", "Strategist", "Firm Accountability"]
    selected_topics: list[SelectedTopic]
    reschedule_decisions: list[RescheduleDecision] = Field(default_factory=list)
    interventions: list[MentorIntervention] = Field(default_factory=list)
    coaching_message: str
    active_recall_questions: list[RecallQuestion] = Field(
        default_factory=list, max_length=3
    )


class WeeklyRollupResponse(BaseModel):
    weekly_profile_summary: str
    weak_tracks: list[str] = Field(default_factory=list)
    best_study_days: list[str] = Field(default_factory=list)
    recurring_blockers: list[str] = Field(default_factory=list)

    @field_validator("weekly_profile_summary")
    @classmethod
    def validate_word_limit(cls, value: str) -> str:
        words = value.strip().split()
        if not words:
            raise ValueError("weekly_profile_summary must not be empty.")
        if len(words) >= 200:
            raise ValueError(
                f"weekly_profile_summary must be under 200 words (got {len(words)})."
            )
        return value.strip()


# ---------------------------------------------------------------------------
# AI Exam Grading Contracts
# ---------------------------------------------------------------------------


class ExamQuestionGrade(BaseModel):
    number: int = Field(ge=1)
    question: str
    user_answer: str = ""
    verdict: Literal["Right", "Wrong", "Partial", "Unanswered"]
    correct_answer: str = ""
    why_wrong: str = ""
    topic_hint: str = ""


class ExamGradingResponse(BaseModel):
    overall_summary: str
    questions: list[ExamQuestionGrade]
    weak_topics: list[str] = Field(default_factory=list)


class ExamScoreSummary(BaseModel):
    score_percent: float = Field(ge=0, le=100)
    right_count: int = Field(ge=0)
    partial_count: int = Field(ge=0)
    wrong_count: int = Field(ge=0)
    unanswered_count: int = Field(ge=0)
    graded_count: int = Field(ge=0)
    result: Literal["Pass", "Needs Review"]

