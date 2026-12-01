import json

from task_scheduler.cli import main


def write_config(tmp_path, users, tasks):
    path = tmp_path / "strategy.json"
    path.write_text(json.dumps({"users": users, "tasks": tasks}))
    return path


def test_run_is_idempotent_and_reports_summary(tmp_path, capsys):
    config = write_config(
        tmp_path,
        {"alice": {"daily_quota": 2}},
        [{"id": "t1", "user": "alice", "time": "12:00", "action": "sync", "target": "/x"}],
    )
    args = ["run", "--config", str(config), "--db", str(tmp_path / "state.db"), "--now", "12:00"]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "12:00 alice sync /x -> executed" in out
    assert "summary: executed=1 quota_exceeded=0 already_run=0 failed=0" in out
    assert main(args) == 0
    assert "already_run=1" in capsys.readouterr().out


def test_quota_exceeded_exits_zero(tmp_path, capsys):
    config = write_config(
        tmp_path,
        {"alice": {"daily_quota": 1}},
        [
            {"id": "t1", "user": "alice", "time": "12:00", "action": "sync", "target": "/x"},
            {"id": "t2", "user": "alice", "time": "12:00", "action": "delete", "target": "/y"},
        ],
    )
    assert main(["run", "--config", str(config), "--db", str(tmp_path / "state.db"), "--now", "12:00"]) == 0
    assert "summary: executed=1 quota_exceeded=1 already_run=0 failed=0" in capsys.readouterr().out


def test_unknown_action_exits_one_and_keeps_running(tmp_path, capsys):
    config = write_config(
        tmp_path,
        {"alice": {"daily_quota": 2}},
        [
            {"id": "t1", "user": "alice", "time": "12:00", "action": "email", "target": "/x"},
            {"id": "t2", "user": "alice", "time": "12:00", "action": "sync", "target": "/y"},
        ],
    )
    assert main(["run", "--config", str(config), "--db", str(tmp_path / "state.db"), "--now", "12:00"]) == 1
    assert "summary: executed=1 quota_exceeded=0 already_run=0 failed=1" in capsys.readouterr().out


def test_invalid_strategy_exits_two(tmp_path, capsys):
    config = tmp_path / "bad.json"
    config.write_text("{")
    assert main(["run", "--config", str(config), "--db", str(tmp_path / "state.db")]) == 2
    assert "error:" in capsys.readouterr().err


def test_corrupt_state_database_exits_two(tmp_path, capsys):
    config = write_config(
        tmp_path,
        {"alice": {"daily_quota": 1}},
        [{"id": "t1", "user": "alice", "time": "12:00", "action": "sync", "target": "/x"}],
    )
    db = tmp_path / "state.db"
    db.write_text("not a database")
    assert main(["run", "--config", str(config), "--db", str(db), "--now", "12:00"]) == 2
    assert "error:" in capsys.readouterr().err


def test_validate_prints_counts(tmp_path, capsys):
    config = write_config(
        tmp_path,
        {"alice": {"daily_quota": 1}},
        [{"id": "t1", "user": "alice", "time": "12:00", "action": "sync", "target": "/x"}],
    )
    assert main(["validate", "--config", str(config)]) == 0
    assert "valid: 1 users, 1 tasks" in capsys.readouterr().out
