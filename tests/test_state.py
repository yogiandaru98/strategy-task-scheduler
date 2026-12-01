from datetime import date, timedelta

import pytest

from task_scheduler.state import SQLiteState, StateError

DAY = date(2026, 12, 1)


def test_quota_reserve_stops_at_limit_and_survives_reopen(tmp_path):
    path = tmp_path / "state.db"
    with SQLiteState(path) as state:
        assert state.try_reserve(DAY, "alice", 2) is True
        assert state.try_reserve(DAY, "alice", 2) is True
        assert state.try_reserve(DAY, "alice", 2) is False
        assert state.usage(DAY, "alice") == 2
    with SQLiteState(path) as reopened:
        assert reopened.try_reserve(DAY, "alice", 2) is False
        assert reopened.usage(DAY, "alice") == 2


def test_quota_is_scoped_per_day_and_release_restores_capacity(tmp_path):
    with SQLiteState(tmp_path / "state.db") as state:
        assert state.try_reserve(DAY, "alice", 1) is True
        assert state.try_reserve(DAY, "alice", 1) is False
        state.release_quota(DAY, "alice")
        assert state.try_reserve(DAY, "alice", 1) is True
        assert state.try_reserve(DAY + timedelta(days=1), "alice", 1) is True
        state.release_quota(DAY, "alice")
        state.release_quota(DAY, "alice")
        assert state.usage(DAY, "alice") == 0


def test_claims_are_idempotent_and_releasable(tmp_path):
    with SQLiteState(tmp_path / "state.db") as state:
        assert state.try_claim(DAY, "t1") is True
        assert state.try_claim(DAY, "t1") is False
        state.release_claim(DAY, "t1")
        assert state.try_claim(DAY, "t1") is True


def test_corrupt_database_raises_state_error(tmp_path):
    path = tmp_path / "state.db"
    path.write_text("not a database")
    with pytest.raises(StateError, match="state database"):
        SQLiteState(path)
