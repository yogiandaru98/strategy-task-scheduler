import logging
from datetime import date, datetime, time

from task_scheduler.actions import ActionExecutor
from task_scheduler.models import Outcome, RetryPolicy, Strategy, Task, User
from task_scheduler.scheduler import Scheduler
from task_scheduler.state import SQLiteState

DAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 12, 0, 30)


def make_task(task_id: str, action: str = "sync", at: time = time(12, 0)) -> Task:
    return Task(task_id, "alice", at, action, f"/target/{task_id}")


def make_strategy(*tasks: Task, quota: int = 3, attempts: int = 1, backoff: float = 0.0) -> Strategy:
    return Strategy(
        users={"alice": User("alice", quota)},
        tasks=tuple(tasks),
        retry=RetryPolicy(attempts, backoff),
    )


def test_runs_only_tasks_due_in_the_current_minute(tmp_path):
    calls = []
    with SQLiteState(tmp_path / "state.db") as state:
        scheduler = Scheduler(
            make_strategy(make_task("due"), make_task("later", at=time(12, 1))),
            ActionExecutor({"sync": calls.append}),
            state,
            state,
        )
        summary = scheduler.run(NOW)
    assert [result.task.id for result in summary.results] == ["due"]
    assert summary.results[0].outcome is Outcome.EXECUTED
    assert summary.counts[Outcome.ALREADY_RUN] == 0
    assert len(calls) == 1


def test_quota_exceeded_task_is_skipped_and_logged(tmp_path, caplog):
    calls = []
    with SQLiteState(tmp_path / "state.db") as state:
        scheduler = Scheduler(
            make_strategy(make_task("first"), make_task("second"), quota=1),
            ActionExecutor({"sync": calls.append}),
            state,
            state,
        )
        with caplog.at_level(logging.WARNING, logger="task_scheduler.scheduler"):
            summary = scheduler.run(NOW)
        assert state.usage(DAY, "alice") == 1
    assert [r.outcome for r in summary.results] == [Outcome.EXECUTED, Outcome.QUOTA_EXCEEDED]
    assert len(calls) == 1
    assert "quota exceeded" in caplog.text
    assert "alice" in caplog.text


def test_unknown_action_fails_only_that_task_and_releases_state(tmp_path, caplog):
    with SQLiteState(tmp_path / "state.db") as state:
        scheduler = Scheduler(
            make_strategy(make_task("bad", action="email"), make_task("good"), quota=1),
            ActionExecutor.default(),
            state,
            state,
        )
        with caplog.at_level(logging.ERROR, logger="task_scheduler.scheduler"):
            summary = scheduler.run(NOW)
        assert [r.outcome for r in summary.results] == [Outcome.FAILED, Outcome.EXECUTED]
        assert "unknown action 'email'" in summary.results[0].detail
        assert state.usage(DAY, "alice") == 1
        assert state.try_claim(DAY, "bad") is True  # failed task released its claim
    assert "task failed" in caplog.text
    assert "bad" in caplog.text


def test_rerun_same_day_does_not_execute_again(tmp_path):
    calls = []
    with SQLiteState(tmp_path / "state.db") as state:
        scheduler = Scheduler(
            make_strategy(make_task("t1")),
            ActionExecutor({"sync": calls.append}),
            state,
            state,
        )
        first = scheduler.run(NOW)
        second = scheduler.run(NOW)
    assert [r.outcome for r in first.results] == [Outcome.EXECUTED]
    assert [r.outcome for r in second.results] == [Outcome.ALREADY_RUN]
    assert len(calls) == 1


def test_retries_transient_failure_with_exponential_backoff(tmp_path):
    attempts = []
    sleeps = []

    def flaky(task):
        attempts.append(task.id)
        if len(attempts) < 3:
            raise RuntimeError("transient")

    with SQLiteState(tmp_path / "state.db") as state:
        scheduler = Scheduler(
            make_strategy(make_task("t1"), attempts=3, backoff=0.1),
            ActionExecutor({"sync": flaky}),
            state,
            state,
            sleep=sleeps.append,
        )
        summary = scheduler.run(NOW)
    assert summary.results[0].outcome is Outcome.EXECUTED
    assert len(attempts) == 3
    assert sleeps == [0.1, 0.2]
