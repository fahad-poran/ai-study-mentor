"""CLI entrypoint for Dynamic AI Study Mentor (`python3 -m study_mentor`)."""

from __future__ import annotations

import argparse
import sys

from study_mentor.ai_client import AIClient
from study_mentor.config import load_config
from study_mentor.notion_client import NotionClient
from study_mentor.runners import (
    run_check_schema,
    run_daily,
    run_grade_exams,
    run_weekly,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="study_mentor",
        description="Dynamic AI Study Mentor for CS Mastery HQ (Notion + LLM).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser(
        "check-schema",
        help="Validate Notion token, database IDs, and required/optional properties.",
    )

    daily_p = sub.add_parser(
        "run-daily",
        help="Run the daily mentor scoring, scheduling, and briefing pipeline.",
    )
    daily_p.add_argument(
        "--mode",
        choices=["normal", "minimum_day", "bonus"],
        default="normal",
        help="Daily execution mode.",
    )
    daily_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Read Notion and run scoring/AI without mutating Notion or sending notifications.",
    )

    weekly_p = sub.add_parser(
        "run-weekly",
        help="Run the Sunday night Weekly Memory Rollup (<200 words).",
    )
    weekly_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate rollup without mutating Notion Mentor Memory.",
    )

    grade_p = sub.add_parser(
        "grade-exams",
        help="Read Weekly Exams pages in Notion, grade answers with AI, and append feedback.",
    )
    grade_p.add_argument(
        "--exam-id",
        default="",
        help="Optional Notion page ID of a single exam to grade.",
    )
    grade_p.add_argument(
        "--all",
        dest="include_all",
        action="store_true",
        help="Re-grade all exams even if they already have a Score.",
    )
    grade_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print grading report without modifying Notion.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config()

    if not config.notion_token:
        print("ERROR: NOTION_TOKEN environment variable is not set.", file=sys.stderr)
        return 1

    notion = NotionClient(config.notion_token)

    if args.command == "check-schema":
        return run_check_schema(config, notion)

    ai_client = AIClient(config)
    if args.command == "run-daily":
        return run_daily(
            config,
            notion,
            ai_client,
            mode=args.mode,
            dry_run=args.dry_run,
        )
    if args.command == "run-weekly":
        return run_weekly(
            config,
            notion,
            ai_client,
            dry_run=args.dry_run,
        )
    if args.command == "grade-exams":
        return run_grade_exams(
            config,
            notion,
            ai_client,
            exam_id=args.exam_id,
            include_all=args.include_all,
            dry_run=args.dry_run,
        )

    return 1


if __name__ == "__main__":
    sys.exit(main())
