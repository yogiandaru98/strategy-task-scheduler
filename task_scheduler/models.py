"""Immutable domain models for task strategies and execution results."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import Enum


class Outcome(Enum):
    EXECUTED = "executed"
    QUOTA_EXCEEDED = "quota_exceeded"
    ALREADY_RUN = "already_run"
    FAILED = "failed"


@dataclass(frozen=True)
class Task:
    id: str
    user: str
    at: time
    action: str
    target: str


@dataclass(frozen=True)
class User:
    name: str
    daily_quota: int


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 1
    backoff_seconds: float = 0.0


@dataclass(frozen=True)
class Strategy:
    users: Mapping[str, User]
    tasks: tuple[Task, ...]
    retry: RetryPolicy = RetryPolicy()


@dataclass(frozen=True)
class TaskResult:
    task: Task
    outcome: Outcome
    detail: str = ""


@dataclass(frozen=True)
class RunSummary:
    day: date
    ran_at: datetime
    results: tuple[TaskResult, ...]

    @property
    def counts(self) -> dict[Outcome, int]:
        totals = {outcome: 0 for outcome in Outcome}
        for result in self.results:
            totals[result.outcome] += 1
        return totals
