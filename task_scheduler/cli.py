"""Command-line interface for validating and running task strategies."""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from collections.abc import Sequence
from datetime import date, datetime

from task_scheduler.actions import ActionExecutor
from task_scheduler.config import StrategyError, load_strategy, parse_hhmm
from task_scheduler.models import Outcome
from task_scheduler.scheduler import Scheduler
from task_scheduler.state import SQLiteState, StateError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="task-scheduler",
        description="Validate and run JSON task strategies with daily per-user quotas.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser("validate", help="Validate a strategy JSON file.")
    validate_parser.add_argument("--config", required=True, help="Path to strategy JSON file.")

    run_parser = subparsers.add_parser("run", help="Run tasks due in the current or specified minute.")
    run_parser.add_argument("--config", required=True, help="Path to strategy JSON file.")
    run_parser.add_argument("--db", required=True, help="Path to SQLite state database.")
    run_parser.add_argument("--now", default=None, help="Override current time as HH:MM (24-hour).")
    run_parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity level.",
    )

    return parser


def _cmd_validate(config_path: str) -> int:
    try:
        strategy = load_strategy(config_path)
    except StrategyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"valid: {len(strategy.users)} users, {len(strategy.tasks)} tasks")
    return 0


def _cmd_run(config_path: str, db_path: str, now_str: str | None, log_level: str) -> int:
    logging.basicConfig(
        level=getattr(logging, log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )

    try:
        strategy = load_strategy(config_path)
    except StrategyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if now_str is None:
        now = datetime.now()
    else:
        parsed_time = parse_hhmm(now_str)
        if parsed_time is None:
            print(f"error: invalid --now value '{now_str}', expected HH:MM", file=sys.stderr)
            return 2
        now = datetime.combine(date.today(), parsed_time)

    try:
        with SQLiteState(db_path) as state:
            scheduler = Scheduler(strategy, ActionExecutor.default(), state, state)
            summary = scheduler.run(now)
    except (StateError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    for result in summary.results:
        print(
            f"{result.task.at.strftime('%H:%M')} {result.task.user} "
            f"{result.task.action} {result.task.target} -> {result.outcome.value}"
        )

    counts = summary.counts
    print(
        f"summary: executed={counts[Outcome.EXECUTED]} "
        f"quota_exceeded={counts[Outcome.QUOTA_EXCEEDED]} "
        f"already_run={counts[Outcome.ALREADY_RUN]} "
        f"failed={counts[Outcome.FAILED]}"
    )

    return 1 if counts[Outcome.FAILED] > 0 else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "validate":
        return _cmd_validate(args.config)
    if args.command == "run":
        return _cmd_run(args.config, args.db, args.now, args.log_level)

    parser.error(f"unknown command: {args.command}")
    return 2
