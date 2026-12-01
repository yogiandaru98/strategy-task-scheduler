from datetime import date, datetime, time
from pathlib import Path

import pytest

from task_scheduler.config import StrategyError, load_strategy, parse_strategy
from task_scheduler.models import (
    Outcome,
    RetryPolicy,
    RunSummary,
    TaskResult,
)

VALID = {
    "users": {"alice": {"daily_quota": 3}},
    "retry": {"attempts": 2, "backoff_seconds": 0.5},
    "tasks": [
        {"id": "t1", "user": "alice", "time": "12:00", "action": "sync", "target": "/data/x"},
    ],
}


def test_parse_strategy_builds_models():
    strategy = parse_strategy(VALID)
    assert strategy.users["alice"].daily_quota == 3
    assert strategy.tasks[0].at == time(12, 0)
    assert strategy.retry == RetryPolicy(attempts=2, backoff_seconds=0.5)
    assert parse_strategy({"users": {"a": {"daily_quota": 1}}, "tasks": []}).retry == RetryPolicy()


def test_parse_strategy_reports_all_validation_errors():
    bad = {
        "users": {"alice": {"daily_quota": 0}},
        "tasks": [
            {"id": "t1", "user": "nobody", "time": "25:00", "action": "sync", "target": "/x"},
            {"id": "t1", "user": "alice", "time": "12:00", "action": "", "target": ""},
        ],
    }
    with pytest.raises(StrategyError) as exc:
        parse_strategy(bad)
    text = "\n".join(exc.value.errors)
    assert "users.alice.daily_quota: must be an integer >= 1" in text
    assert "tasks[0].user: unknown user 'nobody'" in text
    assert "tasks[0].time: invalid time '25:00', expected HH:MM" in text
    assert "tasks[1].id: duplicate task id 't1'" in text
    assert "tasks[1].action: must be a non-empty string" in text
    assert "tasks[1].target: must be a non-empty string" in text


def test_parse_strategy_rejects_invalid_retry_policy():
    with pytest.raises(StrategyError) as exc:
        parse_strategy(
            {
                "users": {"alice": {"daily_quota": 1}},
                "tasks": [],
                "retry": {"attempts": 0, "backoff_seconds": -1},
            }
        )
    text = "\n".join(exc.value.errors)
    assert "retry.attempts: must be an integer between 1 and 10" in text
    assert "retry.backoff_seconds: must be a number >= 0" in text


def test_load_strategy_rejects_malformed_json(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{")
    with pytest.raises(StrategyError, match="invalid JSON"):
        load_strategy(path)


def test_example_strategy_is_valid():
    strategy = load_strategy(Path("examples/strategy.json"))
    assert set(strategy.users) == {"alice", "bob"}
    assert len(strategy.tasks) == 3


def test_run_summary_counts_zero_fill_missing_outcomes():
    task = parse_strategy(VALID).tasks[0]
    summary = RunSummary(
        day=date(2026, 12, 1),
        ran_at=datetime(2026, 12, 1, 12, 0),
        results=(TaskResult(task, Outcome.EXECUTED), TaskResult(task, Outcome.FAILED)),
    )
    assert summary.counts == {
        Outcome.EXECUTED: 1,
        Outcome.FAILED: 1,
        Outcome.QUOTA_EXCEEDED: 0,
        Outcome.ALREADY_RUN: 0,
    }
