"""Unit tests for AI Exam Grading: extraction, scoring, retry validation, ordering, and idempotency."""

from __future__ import annotations

import json
from datetime import date

from study_mentor.ai_client import AIClient
from study_mentor.config import MentorConfig
from study_mentor.exam_grader import compute_exam_score, select_exams_to_grade
from study_mentor.notion_client import NotionClient, extract_blocks_text
from study_mentor.renderer import (
    render_exam_grading_blocks,
    render_exam_grading_markdown,
)
from study_mentor.schemas import (
    ExamGradingResponse,
    ExamQuestionGrade,
    WeeklyExamItem,
)


def _make_config() -> MentorConfig:
    return MentorConfig(
        notion_token="ntn_test",
        topics_db_id="db-topics",
        modules_db_id="db-mods",
        sessions_db_id="db-sess",
        flashcards_db_id="db-cards",
        exams_db_id="db-exams",
        mentor_logs_db_id="db-logs",
        mentor_memory_db_id="db-mem",
        ai_provider="gemini",
        ai_model="gemini-flash-latest",
        ai_weekly_model="gemini-flash-latest",
        gemini_api_key="k",
        openai_api_key="",
        timezone_name="Asia/Dhaka",
        daily_point_cap=6,
        minimum_day_points=2,
        bonus_extra_points=3,
        flashcard_cap=15,
        plan_start_date=date(2026, 12, 1),
        plan_end_date=date(2027, 12, 31),
        telegram_bot_token="",
        telegram_chat_id="",
        discord_webhook_url="",
    )


def test_extract_blocks_text_flattens_nested_and_stops_at_grading_marker() -> None:
    blocks = [
        {
            "type": "heading_2",
            "heading_2": {"rich_text": [{"plain_text": "Q1: What is TCP?"}]},
        },
        {
            "type": "toggle",
            "toggle": {"rich_text": [{"plain_text": "My Answer"}]},
            "_children": [
                {
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [{"plain_text": "Connectionless protocol."}]
                    },
                }
            ],
        },
        {
            "type": "to_do",
            "to_do": {
                "checked": True,
                "rich_text": [{"plain_text": "Option B: 3-way handshake"}],
            },
        },
        {
            "type": "heading_2",
            "heading_2": {"rich_text": [{"plain_text": "AI Grading Report"}]},
        },
        {
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"plain_text": "OLD FEEDBACK SHOULD BE IGNORED"}]
            },
        },
    ]

    text = extract_blocks_text(blocks)
    assert "## Q1: What is TCP?" in text
    assert "[Toggle] My Answer" in text
    assert "Connectionless protocol." in text
    assert "- [x] Option B: 3-way handshake" in text
    assert "OLD FEEDBACK SHOULD BE IGNORED" not in text


def test_compute_exam_score_weights_and_unanswered_option() -> None:
    grading = ExamGradingResponse(
        overall_summary="Solid start, review TCP.",
        questions=[
            ExamQuestionGrade(
                number=1, question="Q1", user_answer="A", verdict="Right"
            ),
            ExamQuestionGrade(
                number=2,
                question="Q2",
                user_answer="B",
                verdict="Partial",
                correct_answer="B and C",
                why_wrong="Missed C",
            ),
            ExamQuestionGrade(
                number=3,
                question="Q3",
                user_answer="Wrong",
                verdict="Wrong",
                correct_answer="Right answer",
                why_wrong="Because X",
            ),
            ExamQuestionGrade(
                number=4, question="Q4", user_answer="", verdict="Unanswered"
            ),
        ],
        weak_topics=["TCP"],
    )

    excl = compute_exam_score(grading, count_unanswered_as_wrong=False)
    assert excl.right_count == 1
    assert excl.partial_count == 1
    assert excl.wrong_count == 1
    assert excl.unanswered_count == 1
    assert excl.graded_count == 3
    assert excl.score_percent == 50.0  # (1 + 0.5 + 0) / 3
    assert excl.result == "Needs Review"

    incl = compute_exam_score(grading, count_unanswered_as_wrong=True)
    assert incl.graded_count == 4
    assert incl.score_percent == 37.5  # 1.5 / 4


def test_select_exams_to_grade_modes() -> None:
    exams = [
        WeeklyExamItem(id="aaaa-1111", title="Exam 1", score=80.0),
        WeeklyExamItem(id="bbbb-2222", title="Exam 2", score=None),
    ]
    assert [e.title for e in select_exams_to_grade(exams)] == ["Exam 2"]
    assert [e.title for e in select_exams_to_grade(exams, include_all=True)] == [
        "Exam 1",
        "Exam 2",
    ]
    assert [e.title for e in select_exams_to_grade(exams, exam_id="aaaa1111")] == [
        "Exam 1"
    ]


def test_render_exam_grading_shows_correct_answer_before_why_wrong() -> None:
    grading = ExamGradingResponse(
        overall_summary="Review UDP vs TCP.",
        questions=[
            ExamQuestionGrade(
                number=1,
                question="What does UDP guarantee?",
                user_answer="Ordered delivery",
                verdict="Wrong",
                correct_answer="UDP is best-effort and does not guarantee ordering or delivery.",
                why_wrong="Ordered reliable delivery is TCP's job, not UDP's.",
            )
        ],
        weak_topics=["UDP vs TCP"],
    )
    summary = compute_exam_score(grading)

    blocks = render_exam_grading_blocks(
        exam_title="Week 1 Exam",
        grading=grading,
        summary=summary,
        run_date=date(2026, 12, 26),
    )
    md = render_exam_grading_markdown(
        exam_title="Week 1 Exam",
        grading=grading,
        summary=summary,
        run_date=date(2026, 12, 26),
    )

    # Check strict ordering in Markdown
    assert md.index("**Correct answer:**") < md.index("**Why you were wrong:**")

    # Check strict ordering in Notion blocks
    bullet_texts = []
    for blk in blocks:
        if blk["type"] == "bulleted_list_item":
            rt = blk["bulleted_list_item"]["rich_text"]
            bullet_texts.append("".join(part["text"]["content"] for part in rt))
    correct_idx = next(i for i, t in enumerate(bullet_texts) if t.startswith("Correct answer:"))
    why_idx = next(i for i, t in enumerate(bullet_texts) if t.startswith("Why you were wrong:"))
    assert correct_idx < why_idx


def test_ai_client_retries_when_wrong_answer_missing_explanation() -> None:
    calls: list[str] = []

    def fake_llm(prompt: str, **kwargs) -> str:
        calls.append(prompt)
        if len(calls) == 1:
            return json.dumps(
                {
                    "overall_summary": "Needs work.",
                    "questions": [
                        {
                            "number": 1,
                            "question": "What is B-Tree height?",
                            "user_answer": "O(n)",
                            "verdict": "Wrong",
                            "correct_answer": "O(log n)",
                            "why_wrong": "",  # missing on attempt 1!
                        }
                    ],
                    "weak_topics": ["B-Trees"],
                }
            )
        return json.dumps(
            {
                "overall_summary": "Needs work.",
                "questions": [
                    {
                        "number": 1,
                        "question": "What is B-Tree height?",
                        "user_answer": "O(n)",
                        "verdict": "Wrong",
                        "correct_answer": "O(log n)",
                        "why_wrong": "High branching factor keeps tree height logarithmic.",
                    }
                ],
                "weak_topics": ["B-Trees"],
            }
        )

    client = AIClient(_make_config(), llm_fn=fake_llm)
    res = client.grade_exam_page(exam_title="Week 1", page_text="Q1: What is B-Tree height?\nO(n)")
    assert len(calls) == 2
    assert res.questions[0].correct_answer == "O(log n)"
    assert "logarithmic" in res.questions[0].why_wrong


def test_replace_or_append_grading_section_preserves_original_questions(monkeypatch) -> None:
    notion = NotionClient("ntn_test")
    deleted_ids: list[str] = []
    appended_blocks: list[dict] = []

    sample_blocks = [
        {"id": "q1", "type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Q1"}]}},
        {"id": "a1", "type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "My answer"}]}},
        {"id": "m1", "type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "AI Grading Report"}]}},
        {"id": "old1", "type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "Old feedback"}]}},
    ]

    monkeypatch.setattr(notion, "fetch_page_blocks", lambda pid, max_depth=0: sample_blocks)
    monkeypatch.setattr(notion, "append_blocks", lambda pid, blks: appended_blocks.extend(blks))

    import study_mentor.notion_client as nc

    def fake_http(method: str, url: str, **kwargs):
        if method == "DELETE":
            deleted_ids.append(url.rsplit("/", 1)[-1])
        return 200, "{}"

    monkeypatch.setattr(nc, "http_json_request", fake_http)

    notion.replace_or_append_grading_section(
        "exam-page-1",
        [{"object": "block", "type": "heading_2", "heading_2": {"rich_text": []}}],
    )
    assert deleted_ids == ["m1", "old1"]
    assert "q1" not in deleted_ids
    assert "a1" not in deleted_ids
    assert len(appended_blocks) == 1
