"""Deterministic exam scoring and selection helpers."""

from __future__ import annotations

from study_mentor.schemas import ExamGradingResponse, ExamScoreSummary, WeeklyExamItem

PASS_THRESHOLD_PERCENT = 70.0


def compute_exam_score(
    grading: ExamGradingResponse,
    *,
    count_unanswered_as_wrong: bool = False,
) -> ExamScoreSummary:
    """Compute numeric exam score deterministically from AI verdicts.

    Weights: Right = 1.0, Partial = 0.5, Wrong = 0.0.
    By default, Unanswered questions are excluded from the denominator.
    """
    right = sum(1 for q in grading.questions if q.verdict == "Right")
    partial = sum(1 for q in grading.questions if q.verdict == "Partial")
    wrong = sum(1 for q in grading.questions if q.verdict == "Wrong")
    unanswered = sum(1 for q in grading.questions if q.verdict == "Unanswered")

    graded = right + partial + wrong + (unanswered if count_unanswered_as_wrong else 0)
    if graded <= 0:
        return ExamScoreSummary(
            score_percent=0.0,
            right_count=right,
            partial_count=partial,
            wrong_count=wrong,
            unanswered_count=unanswered,
            graded_count=0,
            result="Needs Review",
        )

    earned = right * 1.0 + partial * 0.5
    pct = round((earned / graded) * 100.0, 1)
    result = "Pass" if pct >= PASS_THRESHOLD_PERCENT else "Needs Review"
    return ExamScoreSummary(
        score_percent=pct,
        right_count=right,
        partial_count=partial,
        wrong_count=wrong,
        unanswered_count=unanswered,
        graded_count=graded,
        result=result,
    )


def select_exams_to_grade(
    exams: list[WeeklyExamItem],
    *,
    exam_id: str = "",
    include_all: bool = False,
) -> list[WeeklyExamItem]:
    """Select which Weekly Exams pages to grade."""
    target = exam_id.replace("-", "").strip().lower()
    if target:
        return [
            e
            for e in exams
            if e.id.replace("-", "").strip().lower() == target
        ]
    if include_all:
        return list(exams)
    return [e for e in exams if e.score is None]
