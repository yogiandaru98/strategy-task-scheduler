"""JSON decoding and full-document validation for task strategies."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import time
from pathlib import Path
from types import MappingProxyType

from task_scheduler.models import RetryPolicy, Strategy, Task, User

HHMM_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class StrategyError(ValueError):
    """Raised when a strategy file cannot be read, decoded, or validated."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors: tuple[str, ...] = tuple(errors)
        super().__init__("invalid strategy:\n- " + "\n- ".join(self.errors))


def parse_hhmm(value: object) -> time | None:
    """Parse a strict HH:MM 24-hour string into a time object, or return None."""
    if not isinstance(value, str):
        return None
    match = HHMM_PATTERN.match(value)
    if match is None:
        return None
    return time(int(match.group(1)), int(match.group(2)))


def parse_strategy(data: object) -> Strategy:
    """Validate a decoded JSON structure and build a Strategy."""
    if not isinstance(data, dict):
        raise StrategyError(["strategy: expected a JSON object"])

    errors: list[str] = []
    users: dict[str, User] = {}
    configured_users: set[str] = set()

    raw_users = data.get("users")
    if not isinstance(raw_users, dict) or not raw_users:
        errors.append("users: expected a non-empty object")
    else:
        for name, raw_user in raw_users.items():
            if not isinstance(name, str) or not name.strip():
                errors.append(f"users.{name}: user name must be a non-empty string")
                continue
            configured_users.add(name)
            quota = raw_user.get("daily_quota") if isinstance(raw_user, dict) else None
            if isinstance(quota, bool) or not isinstance(quota, int) or quota < 1:
                errors.append(f"users.{name}.daily_quota: must be an integer >= 1")
            else:
                users[name] = User(name=name, daily_quota=quota)

    retry_policy = RetryPolicy()
    if "retry" in data and data["retry"] is not None:
        raw_retry = data["retry"]
        if not isinstance(raw_retry, dict):
            errors.append("retry: expected an object")
        else:
            attempts = raw_retry.get("attempts", 1)
            backoff = raw_retry.get("backoff_seconds", 0.0)
            attempts_ok = not isinstance(attempts, bool) and isinstance(attempts, int) and 1 <= attempts <= 10
            backoff_ok = not isinstance(backoff, bool) and isinstance(backoff, (int, float)) and backoff >= 0
            if not attempts_ok:
                errors.append("retry.attempts: must be an integer between 1 and 10")
            if not backoff_ok:
                errors.append("retry.backoff_seconds: must be a number >= 0")
            if attempts_ok and backoff_ok:
                retry_policy = RetryPolicy(attempts=attempts, backoff_seconds=float(backoff))

    tasks: list[Task] = []
    seen_ids: set[str] = set()
    raw_tasks = data.get("tasks")
    if not isinstance(raw_tasks, list):
        errors.append("tasks: expected an array")
    else:
        for index, raw_task in enumerate(raw_tasks):
            if not isinstance(raw_task, dict):
                errors.append(f"tasks[{index}]: expected an object")
                continue

            task_valid = True

            task_id = raw_task.get("id")
            if not isinstance(task_id, str) or not task_id.strip():
                errors.append(f"tasks[{index}].id: must be a non-empty string")
                task_valid = False
            elif task_id in seen_ids:
                errors.append(f"tasks[{index}].id: duplicate task id '{task_id}'")
                task_valid = False
            else:
                seen_ids.add(task_id)

            user = raw_task.get("user")
            if not isinstance(user, str) or user not in configured_users:
                errors.append(f"tasks[{index}].user: unknown user '{user}'")
                task_valid = False

            raw_time = raw_task.get("time")
            parsed_time = parse_hhmm(raw_time)
            if parsed_time is None:
                errors.append(f"tasks[{index}].time: invalid time '{raw_time}', expected HH:MM")
                task_valid = False

            action = raw_task.get("action")
            if not isinstance(action, str) or not action.strip():
                errors.append(f"tasks[{index}].action: must be a non-empty string")
                task_valid = False

            target = raw_task.get("target")
            if not isinstance(target, str) or not target.strip():
                errors.append(f"tasks[{index}].target: must be a non-empty string")
                task_valid = False

            if task_valid:
                assert isinstance(task_id, str)
                assert isinstance(user, str)
                assert parsed_time is not None
                assert isinstance(action, str)
                assert isinstance(target, str)
                tasks.append(
                    Task(
                        id=task_id,
                        user=user,
                        at=parsed_time,
                        action=action,
                        target=target,
                    )
                )

    if errors:
        raise StrategyError(errors)

    return Strategy(
        users=MappingProxyType(users),
        tasks=tuple(tasks),
        retry=retry_policy,
    )


def load_strategy(path: str | Path) -> Strategy:
    """Read, decode, and validate a strategy JSON file."""
    file_path = Path(path)
    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise StrategyError([f"cannot read {path}: {exc}"]) from exc

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise StrategyError([f"invalid JSON: {exc.msg}"]) from exc

    return parse_strategy(data)
