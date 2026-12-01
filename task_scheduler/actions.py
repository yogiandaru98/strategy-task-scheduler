"""Action registry and simulated default handlers."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from task_scheduler.models import Task

logger = logging.getLogger(__name__)

Handler = Callable[[Task], None]


class UnknownActionError(LookupError):
    """Raised when a task references an unregistered action name."""


def _simulated_handler(action_name: str) -> Handler:
    def _handle(task: Task) -> None:
        logger.info("simulated %s target=%s user=%s", action_name, task.target, task.user)

    return _handle


class ActionExecutor:
    """Dispatches tasks to registered action handlers."""

    def __init__(self, handlers: Mapping[str, Handler]) -> None:
        self._handlers: dict[str, Handler] = dict(handlers)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._handlers)

    def execute(self, task: Task) -> None:
        handler = self._handlers.get(task.action)
        if handler is None:
            raise UnknownActionError(f"unknown action {task.action!r}")
        handler(task)

    @classmethod
    def default(cls) -> ActionExecutor:
        return cls(
            {
                name: _simulated_handler(name)
                for name in ("sync", "backup", "delete")
            }
        )
