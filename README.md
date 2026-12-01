# Strategy Task Scheduler

A modular, zero-runtime-dependency Python package that loads validated JSON task strategies, executes due tasks under per-user daily quotas, and persists idempotency and quota state in SQLite.

## Quickstart

Create a virtual environment and install `pytest` (Windows PowerShell / Git Bash from the repository root):

```bash
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install pytest
.venv/Scripts/python.exe -m pytest -q
```

Validate and run the sample strategy:

```bash
.venv/Scripts/python.exe -m task_scheduler validate --config examples/strategy.json
.venv/Scripts/python.exe -m task_scheduler run --config examples/strategy.json --db .demo.db --now 12:00
.venv/Scripts/python.exe -m task_scheduler run --config examples/strategy.json --db .demo.db --now 12:00
```

## Architecture

| Module | Responsibility |
|---|---|
| `task_scheduler/__init__.py` | Package marker. |
| `task_scheduler/models.py` | Frozen domain types (`Task`, `User`, `RetryPolicy`, `Strategy`, `Outcome`, `TaskResult`, `RunSummary`). |
| `task_scheduler/config.py` | UTF-8 JSON decoding and full-document structural validation into `Strategy`, aggregating all errors in `StrategyError`. |
| `task_scheduler/actions.py` | Action-name-to-handler registry (`ActionExecutor`) and simulated `sync`, `backup`, and `delete` handlers. |
| `task_scheduler/state.py` | `QuotaStore` and `ExecutionStore` protocols plus `SQLiteState` for durable, atomic quota reservation and daily task claims. |
| `task_scheduler/scheduler.py` | Exact-minute due selection, daily claim, quota reservation, bounded retries with exponential backoff, rollback on failure, and structured logging. |
| `task_scheduler/cli.py` | `argparse` `validate` and `run` commands, logging setup, stdout/stderr formatting, and process exit codes. |
| `task_scheduler/__main__.py` | `python -m task_scheduler` module entry point. |

## Strategy Format

Strategies are JSON objects with three top-level keys (`retry` is optional):

```json
{
  "users": {
    "alice": {"daily_quota": 3},
    "bob": {"daily_quota": 5}
  },
  "retry": {"attempts": 1, "backoff_seconds": 0.0},
  "tasks": [
    {"id": "alice-sync-x", "user": "alice", "time": "12:00", "action": "sync", "target": "/data/x"}
  ]
}
```

Validation checks the entire document and reports every error together:

- `users`: non-empty object; each `daily_quota` must be an integer `>= 1` (booleans rejected).
- `tasks`: array of objects (may be empty).
- `tasks[i].id`: non-empty string, unique across the strategy.
- `tasks[i].user`: must reference a configured user in `users`.
- `tasks[i].time`: strict 24-hour `HH:MM` format (`00:00` through `23:59`).
- `tasks[i].action` / `tasks[i].target`: non-empty strings.
- `retry` (optional): object with integer `attempts` in `1..10` and numeric `backoff_seconds >= 0`.

## Execution Semantics

- **Exact-minute matching:** a task is due only when `task.at.hour == now.hour and task.at.minute == now.minute`. There is no implicit catch-up for missed minutes; replay a specific minute explicitly with `--now HH:MM`.
- **Daily idempotency:** each task executes at most once per calendar day (`(day, task_id)`). Rerunning in the same minute or after a restart reports `already_run` without calling the handler again.
- **Per-user daily quota:** quotas are scoped by `(day, user)` and reset automatically on date rollover. Only successful executions consume quota.
- **Failure isolation & rollback:** an unknown action or raising handler marks only that task `failed`, releases both its quota reservation and daily claim, logs the traceback with task context, and allows subsequent due tasks to continue.
- **Bounded retries:** transient handler errors are retried up to `retry.attempts` times with exponential backoff (`backoff_seconds * 2 ** (attempt - 1)`).

## CLI Reference

### `validate`

```bash
python -m task_scheduler validate --config PATH
```

- Prints `valid: N users, M tasks` and exits `0` on success.
- Prints `error: ...` to stderr and exits `2` if the file cannot be read, is invalid JSON, or fails validation.

### `run`

```bash
python -m task_scheduler run --config PATH --db PATH [--now HH:MM] [--log-level DEBUG|INFO|WARNING|ERROR]
```

- Prints one line per due task: `HH:MM <user> <action> <target> -> <outcome>`
- Prints a final summary line: `summary: executed=N quota_exceeded=N already_run=N failed=N`
- Exit codes:
  - `0`: run completed with no failed tasks (`quota_exceeded` and `already_run` do not cause a non-zero exit).
  - `1`: one or more due tasks failed.
  - `2`: invalid strategy, invalid `--now` format, or unreadable/corrupt SQLite state database.

## Scaling Notes

- Trigger `run` once per minute via an external timer (cron, systemd timer, or Windows Task Scheduler).
- SQLite is well suited for single-node deployments and moderate daily volumes.
- To scale to tens of thousands of tasks per day across multiple workers, replace `SQLiteState` with a PostgreSQL-backed implementation and dispatch due tasks onto a message queue / worker pool partitioned by user or task shard.
- Preserve the `(day, task_id)` idempotency key and atomic conditional quota update (`WHERE used < limit`) at the database layer.
- Add structured metrics (execution latency, quota rejections, retry counts) and a dead-letter queue for tasks that exhaust retries.

## Reusable Seams

- `task_scheduler.config.load_strategy` / `parse_strategy`: reusable strategy loader and validator for CLI, HTTP, or queue ingestion layers.
- `task_scheduler.actions.ActionExecutor`: pluggable action registry; pass custom handler mappings to integrate real services without changing scheduler logic.
- `task_scheduler.state.QuotaStore` and `ExecutionStore`: small `Protocol` interfaces allowing SQLite to be swapped for PostgreSQL, Redis, or in-memory test doubles.
- `task_scheduler.scheduler.Scheduler`: pure orchestration component with injectable clock (`now`) and `sleep` function for deterministic testing.

## Assumptions

- Requirements for modular structure, validation rules, SQLite persistence, retry policy, and CLI flags follow the reconstructed specification.
- HTTP ingestion, authentication, distributed locking, catch-up scheduling, and real filesystem/network side effects for `sync`, `backup`, and `delete` are intentionally out of scope.
