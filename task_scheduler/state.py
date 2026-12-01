"""SQLite-backed quota and daily execution state stores."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Protocol


class StateError(RuntimeError):
    """Raised when the persistent state store cannot be opened or initialized."""


class QuotaStore(Protocol):
    def try_reserve(self, day: date, user: str, limit: int) -> bool: ...

    def release_quota(self, day: date, user: str) -> None: ...

    def usage(self, day: date, user: str) -> int: ...


class ExecutionStore(Protocol):
    def try_claim(self, day: date, task_id: str) -> bool: ...

    def release_claim(self, day: date, task_id: str) -> None: ...


class SQLiteState:
    """Persistent QuotaStore and ExecutionStore backed by SQLite."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._conn = sqlite3.connect(str(self._path))
        try:
            self._init_schema()
        except sqlite3.DatabaseError as exc:
            self._conn.close()
            raise StateError(f"state database {path}: {exc}") from exc

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS quota_usage (
                  day TEXT NOT NULL,
                  user TEXT NOT NULL,
                  used INTEGER NOT NULL DEFAULT 0 CHECK (used >= 0),
                  PRIMARY KEY (day, user)
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS executions (
                  day TEXT NOT NULL,
                  task_id TEXT NOT NULL,
                  PRIMARY KEY (day, task_id)
                )
                """
            )

    def try_reserve(self, day: date, user: str, limit: int) -> bool:
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO quota_usage (day, user, used) VALUES (?, ?, 1)
                ON CONFLICT(day, user) DO UPDATE SET used = used + 1 WHERE used < ?
                """,
                (day.isoformat(), user, limit),
            )
            return cursor.rowcount == 1

    def release_quota(self, day: date, user: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                UPDATE quota_usage
                SET used = used - 1
                WHERE day = ? AND user = ? AND used > 0
                """,
                (day.isoformat(), user),
            )

    def usage(self, day: date, user: str) -> int:
        row = self._conn.execute(
            "SELECT used FROM quota_usage WHERE day = ? AND user = ?",
            (day.isoformat(), user),
        ).fetchone()
        return int(row[0]) if row is not None else 0

    def try_claim(self, day: date, task_id: str) -> bool:
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO executions (day, task_id) VALUES (?, ?)
                ON CONFLICT(day, task_id) DO NOTHING
                """,
                (day.isoformat(), task_id),
            )
            return cursor.rowcount == 1

    def release_claim(self, day: date, task_id: str) -> None:
        with self._conn:
            self._conn.execute(
                "DELETE FROM executions WHERE day = ? AND task_id = ?",
                (day.isoformat(), task_id),
            )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> SQLiteState:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()
