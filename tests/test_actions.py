import logging
from datetime import time

import pytest

from task_scheduler.actions import ActionExecutor, UnknownActionError
from task_scheduler.models import Task


def make_task(action: str) -> Task:
    return Task("t1", "alice", time(12, 0), action, "/data/x")


def test_execute_dispatches_task_to_handler():
    seen = []
    ActionExecutor({"sync": seen.append}).execute(make_task("sync"))
    assert seen == [make_task("sync")]


def test_unknown_action_raises_named_error():
    with pytest.raises(UnknownActionError, match="unknown action 'email'"):
        ActionExecutor.default().execute(make_task("email"))


def test_default_actions_are_sync_backup_delete():
    assert ActionExecutor.default().names == frozenset({"sync", "backup", "delete"})


def test_default_handler_logs_simulated_execution(caplog):
    with caplog.at_level(logging.INFO, logger="task_scheduler.actions"):
        ActionExecutor.default().execute(make_task("sync"))
    assert "simulated sync" in caplog.text
    assert "/data/x" in caplog.text
