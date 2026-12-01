"""Core scheduler orchestration: due selection, idempotency, quotas, retries."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime

from task_scheduler.actions import ActionExecutor
from task_scheduler.models import Outcome, RunSummary, Strategy, Task, TaskResult
from task_scheduler.state import ExecutionStore, QuotaStore

logger = logging.getLogger(__name__)


class Scheduler:
    """Executes due tasks under per-user daily quotas and daily idempotency."""

    def __init__(
        self,
        strategy: Strategy,
        executor: ActionExecutor,
        quota: QuotaStore,
        executions: ExecutionStore,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._strategy = strategy
        self._executor = executor
        self._quota = quota
        self._executions = executions
        self._sleep = sleep

    def run(self, now: datetime) -> RunSummary:
        day = now.date()
        results: list[TaskResult] = []

        for task in self._strategy.tasks:
            if task.at.hour != now.hour or task.at.minute != now.minute:
                continue

            if not self._executions.try_claim(day, task.id):
                logger.info("already executed today task_id=%s", task.id)
                results.append(TaskResult(task=task, outcome=Outcome.ALREADY_RUN))
                continue

            limit = self._strategy.users[task.user].daily_quota
            if not self._quota.try_reserve(day, task.user, limit):
                self._executions.release_claim(day, task.id)
                logger.warning(
                    "quota exceeded task_id=%s user=%s limit=%d",
                    task.id,
                    task.user,
                    limit,
                )
                results.append(TaskResult(task=task, outcome=Outcome.QUOTA_EXCEEDED))
                continue

            try:
                self._execute_with_retry(task)
            except Exception as exc:
                self._quota.release_quota(day, task.user)
                self._executions.release_claim(day, task.id)
                detail = f"{type(exc).__name__}: {exc}"
                logger.error("task failed task_id=%s: %s", task.id, detail, exc_info=True)
                results.append(TaskResult(task=task, outcome=Outcome.FAILED, detail=detail))
                continue

            logger.info(
                "executed task_id=%s user=%s action=%s",
                task.id,
                task.user,
                task.action,
            )
            results.append(TaskResult(task=task, outcome=Outcome.EXECUTED))

        return RunSummary(day=day, ran_at=now, results=tuple(results))

    def _execute_with_retry(self, task: Task) -> None:
        attempts = self._strategy.retry.attempts
        backoff = self._strategy.retry.backoff_seconds
        for attempt in range(1, attempts + 1):
            try:
                self._executor.execute(task)
                return
            except Exception:
                if attempt >= attempts:
                    raise
                logger.warning("retry task_id=%s attempt=%d/%d", task.id, attempt, attempts)
                self._sleep(backoff * (2 ** (attempt - 1)))
