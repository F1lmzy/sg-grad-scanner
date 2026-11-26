"""Durable task ledger for long-running agent work.

SQLite is the source of truth, not the model's context window.  Every task has
one row, every attempt has a run row, and every consequential action is an
append-only event.  Workers hold a lease with a fencing token so a killed cron
tick or a restarted worker cannot commit stale results.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

STATUSES = (
    "queued",
    "leased",
    "running",
    "succeeded",
    "failed",
    "blocked",
    "cancelled",
)
ACTIVE_STATUSES = ("leased", "running")
TERMINAL_STATUSES = ("succeeded", "failed", "blocked", "cancelled")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    dedupe_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK(status IN ('queued','leased','running','succeeded','failed','blocked','cancelled')),
    priority INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT,
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    not_before TEXT,
    lease_token TEXT,
    lease_owner TEXT,
    lease_expires_at TEXT,
    session_id TEXT,
    pid INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    UNIQUE(kind, dedupe_key)
);
CREATE INDEX IF NOT EXISTS tasks_ready_idx
    ON tasks(status, not_before, priority DESC, id);
CREATE INDEX IF NOT EXISTS tasks_lease_idx
    ON tasks(status, lease_expires_at);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    attempt INTEGER NOT NULL,
    worker_id TEXT,
    pid INTEGER,
    session_id TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    exit_code INTEGER,
    duration_ms INTEGER,
    cost REAL NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    prompt_path TEXT,
    transcript_path TEXT,
    result_json TEXT,
    error TEXT
);
CREATE INDEX IF NOT EXISTS runs_task_idx ON runs(task_id, id);
CREATE INDEX IF NOT EXISTS runs_started_idx ON runs(started_at);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    run_id INTEGER,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS events_task_idx ON events(task_id, id);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    run_id INTEGER,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT,
    bytes INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS artifacts_task_idx ON artifacts(task_id, id);
"""


# --------------------------------------------------------------------------
# Time helpers
# --------------------------------------------------------------------------


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime | None = None) -> str:
    moment = value or utc_now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def parse_iso(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))  # noqa: FURB162
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _loads(value: str | None, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError):
        return default
    return parsed


# --------------------------------------------------------------------------
# Connection / schema
# --------------------------------------------------------------------------


def connect(path: str | Path) -> sqlite3.Connection:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["payload"] = _loads(payload.pop("payload_json", "{}"), {})
    payload["result"] = _loads(payload.pop("result_json", None), None)
    return payload


# --------------------------------------------------------------------------
# Enqueue / read
# --------------------------------------------------------------------------


def enqueue(
    conn: sqlite3.Connection,
    kind: str,
    dedupe_key: str,
    payload: dict[str, Any] | None = None,
    *,
    priority: int = 0,
    max_attempts: int = 3,
    not_before: str | None = None,
    requeue: bool = False,
) -> dict[str, Any]:
    """Insert a task, or return the existing row with the same dedupe key.

    ``requeue`` is deliberately explicit: a completed search should not run
    again just because a scheduler restarted, while an operator may want to
    retry a failed task.
    """
    moment = iso()
    key = str(dedupe_key or "").strip()
    if not key:
        raise ValueError("dedupe_key is required")
    all_payload = _dumps(payload or {})
    existing = conn.execute(
        "SELECT * FROM tasks WHERE kind=? AND dedupe_key=?", (kind, key)
    ).fetchone()
    if existing is None:
        cursor = conn.execute(
            """INSERT INTO tasks
               (kind, dedupe_key, status, priority, payload_json, max_attempts,
                not_before, created_at, updated_at)
               VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?)""",
            (kind, key, int(priority), all_payload, max(1, int(max_attempts)), not_before, moment, moment),
        )
        conn.commit()
        return _row(conn.execute("SELECT * FROM tasks WHERE id=?", (cursor.lastrowid,)).fetchone()) or {}

    row = _row(existing) or {}
    if requeue and row["status"] in TERMINAL_STATUSES:
        conn.execute(
            """UPDATE tasks SET status='queued', attempts=0, result_json=NULL,
               error=NULL, not_before=?, lease_token=NULL, lease_owner=NULL,
               lease_expires_at=NULL, pid=NULL, started_at=NULL, finished_at=NULL,
               updated_at=?, payload_json=?, max_attempts=?
               WHERE id=?""",
            (not_before, moment, all_payload, max(1, int(max_attempts)), row["id"]),
        )
        conn.commit()
        return _row(conn.execute("SELECT * FROM tasks WHERE id=?", (row["id"],)).fetchone()) or {}
    return row


def get_task(conn: sqlite3.Connection, task_id: int) -> dict[str, Any] | None:
    return _row(conn.execute("SELECT * FROM tasks WHERE id=?", (int(task_id),)).fetchone())


def get_task_by_key(
    conn: sqlite3.Connection, kind: str, dedupe_key: str
) -> dict[str, Any] | None:
    return _row(
        conn.execute(
            "SELECT * FROM tasks WHERE kind=? AND dedupe_key=?", (kind, dedupe_key)
        ).fetchone()
    )


def list_tasks(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status=?")
        params.append(status)
    if kind:
        clauses.append("kind=?")
        params.append(kind)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM tasks{where} ORDER BY id DESC LIMIT ?", (*params, max(1, limit))
    ).fetchall()
    return [_row(row) or {} for row in rows]


def pending_count(conn: sqlite3.Connection) -> int:
    return int(
        conn.execute("SELECT COUNT(*) FROM tasks WHERE status='queued'").fetchone()[0]
    )


# --------------------------------------------------------------------------
# Lease / claim
# --------------------------------------------------------------------------


def _requeue_expired(conn: sqlite3.Connection, moment: datetime) -> int:
    """Return expired work to the queue, or block uncertain submissions.

    An ``apply_submit`` task is irreversible.  If its worker died after the
    submission started, the only safe answer is human review, never an
    automatic retry.
    """
    stamp = iso(moment)
    rows = conn.execute(
        """SELECT * FROM tasks
           WHERE status IN ('leased','running')
             AND lease_expires_at IS NOT NULL AND lease_expires_at < ?""",
        (stamp,),
    ).fetchall()
    changed = 0
    for row in rows:
        payload = _loads(row["payload_json"], {})
        irreversible = bool(payload.get("irreversible")) or row["kind"].endswith(
            ("submit", "apply_submit")
        )
        if irreversible and row["status"] == "running":
            conn.execute(
                """UPDATE tasks SET status='blocked', error=?,
                   lease_token=NULL, lease_owner=NULL, lease_expires_at=NULL,
                   pid=NULL, updated_at=?
                   WHERE id=?""",
                (
                    "worker disappeared during an irreversible step; verify the receipt before requeue",
                    stamp,
                    row["id"],
                ),
            )
        elif int(row["attempts"] or 0) >= int(row["max_attempts"] or 1):
            conn.execute(
                """UPDATE tasks SET status='failed', error=?,
                   lease_token=NULL, lease_owner=NULL, lease_expires_at=NULL,
                   pid=NULL, finished_at=?, updated_at=?
                   WHERE id=?""",
                ("lease expired after maximum attempts", stamp, stamp, row["id"]),
            )
        else:
            conn.execute(
                """UPDATE tasks SET status='queued', not_before=?, error=?,
                   lease_token=NULL, lease_owner=NULL, lease_expires_at=NULL,
                   pid=NULL, updated_at=?
                   WHERE id=?""",
                (stamp, "lease expired; requeued", stamp, row["id"]),
            )
        changed += 1
    return changed


def recover_expired(conn: sqlite3.Connection, now: datetime | None = None) -> int:
    """Public wrapper used by the supervisor and status commands."""
    moment = now or utc_now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        changed = _requeue_expired(conn, moment)
        conn.commit()
        return changed
    except Exception:
        conn.rollback()
        raise


def claim_next(
    conn: sqlite3.Connection,
    worker_id: str,
    *,
    lease_seconds: int = 1200,
    kinds: Iterable[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    moment = now or utc_now()
    stamp = iso(moment)
    conn.execute("BEGIN IMMEDIATE")
    try:
        _requeue_expired(conn, moment)
        clauses = ["status='queued'", "(not_before IS NULL OR not_before <= ?)"]
        params: list[Any] = [stamp]
        kind_list = [str(item) for item in (kinds or []) if str(item).strip()]
        if kind_list:
            clauses.append("kind IN (" + ",".join("?" for _ in kind_list) + ")")
            params.extend(kind_list)
        row = conn.execute(
            f"""SELECT * FROM tasks WHERE {' AND '.join(clauses)}
                ORDER BY priority DESC, id ASC LIMIT 1""",
            tuple(params),
        ).fetchone()
        if row is None:
            conn.commit()
            return None
        token = uuid.uuid4().hex
        expires = iso(moment + timedelta(seconds=max(60, int(lease_seconds))))
        conn.execute(
            """UPDATE tasks SET status='leased', attempts=attempts+1,
               lease_token=?, lease_owner=?, lease_expires_at=?, updated_at=?
               WHERE id=?""",
            (token, worker_id, expires, stamp, row["id"]),
        )
        claimed = conn.execute("SELECT * FROM tasks WHERE id=?", (row["id"],)).fetchone()
        conn.commit()
        return _row(claimed)
    except Exception:
        conn.rollback()
        raise


def mark_running(
    conn: sqlite3.Connection,
    task_id: int,
    token: str,
    *,
    pid: int | None = None,
    lease_seconds: int = 1200,
) -> bool:
    moment = utc_now()
    expires = iso(moment + timedelta(seconds=max(60, int(lease_seconds))))
    cursor = conn.execute(
        """UPDATE tasks SET status='running', pid=?, lease_expires_at=?,
           started_at=COALESCE(started_at, ?), updated_at=?
           WHERE id=? AND lease_token=? AND status IN ('leased','running')""",
        (pid, expires, iso(moment), iso(moment), int(task_id), token),
    )
    conn.commit()
    return cursor.rowcount == 1


def set_session(
    conn: sqlite3.Connection, task_id: int, token: str, session_id: str
) -> None:
    if not session_id:
        return
    conn.execute(
        "UPDATE tasks SET session_id=?, updated_at=? WHERE id=? AND lease_token=?",
        (session_id, iso(), int(task_id), token),
    )
    conn.commit()


def heartbeat(
    conn: sqlite3.Connection,
    task_id: int,
    token: str,
    *,
    lease_seconds: int = 1200,
) -> bool:
    moment = utc_now()
    expires = iso(moment + timedelta(seconds=max(60, int(lease_seconds))))
    cursor = conn.execute(
        """UPDATE tasks SET lease_expires_at=?, updated_at=?
           WHERE id=? AND lease_token=? AND status IN ('leased','running')""",
        (expires, iso(moment), int(task_id), token),
    )
    conn.commit()
    return cursor.rowcount == 1


def finish(
    conn: sqlite3.Connection,
    task_id: int,
    token: str,
    status: str,
    *,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    session_id: str | None = None,
) -> bool:
    if status not in TERMINAL_STATUSES:
        raise ValueError(f"invalid terminal status: {status}")
    moment = iso()
    cursor = conn.execute(
        """UPDATE tasks SET status=?, result_json=?, error=?, finished_at=?,
           lease_token=NULL, lease_owner=NULL, lease_expires_at=NULL, pid=NULL,
           session_id=COALESCE(NULLIF(?, ''), session_id), updated_at=?
           WHERE id=? AND lease_token=? AND status IN ('leased','running')""",
        (
            status,
            _dumps(result) if result is not None else None,
            (error or "")[:4000] or None,
            moment,
            session_id,
            moment,
            int(task_id),
            token,
        ),
    )
    conn.commit()
    return cursor.rowcount == 1


def release(
    conn: sqlite3.Connection,
    task_id: int,
    token: str,
    error: str,
    *,
    retry_in_seconds: int = 120,
    final_status: str = "failed",
) -> str:
    """Release a lease and either retry with backoff or stop.

    Returns the resulting status.  The caller decides whether the failure is
    retryable; ``attempts`` was already incremented by ``claim_next``.
    """
    row = conn.execute(
        "SELECT attempts, max_attempts FROM tasks WHERE id=? AND lease_token=?",
        (int(task_id), token),
    ).fetchone()
    if row is None:
        raise ValueError("task is not leased with this token")
    moment = utc_now()
    if int(row["attempts"]) < int(row["max_attempts"]):
        not_before = iso(moment + timedelta(seconds=max(10, int(retry_in_seconds))))
        conn.execute(
            """UPDATE tasks SET status='queued', not_before=?, error=?,
               lease_token=NULL, lease_owner=NULL, lease_expires_at=NULL,
               pid=NULL, updated_at=?
               WHERE id=? AND lease_token=?""",
            (not_before, (error or "")[:4000], iso(moment), int(task_id), token),
        )
        conn.commit()
        return "queued"
    conn.execute(
        """UPDATE tasks SET status=?, error=?, finished_at=?,
           lease_token=NULL, lease_owner=NULL, lease_expires_at=NULL, pid=NULL,
           updated_at=?
           WHERE id=? AND lease_token=?""",
        (final_status, (error or "")[:4000], iso(moment), iso(moment), int(task_id), token),
    )
    conn.commit()
    return final_status


def cancel(conn: sqlite3.Connection, task_id: int, reason: str = "") -> bool:
    cursor = conn.execute(
        """UPDATE tasks SET status='cancelled', error=?, finished_at=?, updated_at=?,
           lease_token=NULL, lease_owner=NULL, lease_expires_at=NULL, pid=NULL
           WHERE id=? AND status IN ('queued','leased','running')""",
        (reason[:4000], iso(), iso(), int(task_id)),
    )
    conn.commit()
    return cursor.rowcount == 1


# --------------------------------------------------------------------------
# Runs / events / artifacts
# --------------------------------------------------------------------------


def start_run(
    conn: sqlite3.Connection,
    task_id: int,
    attempt: int,
    *,
    worker_id: str = "",
    pid: int | None = None,
    session_id: str = "",
    prompt_path: str = "",
) -> int:
    cursor = conn.execute(
        """INSERT INTO runs
           (task_id, attempt, worker_id, pid, session_id, started_at, prompt_path)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (int(task_id), int(attempt), worker_id, pid, session_id, iso(), prompt_path),
    )
    conn.commit()
    return int(cursor.lastrowid)


def finish_run(
    conn: sqlite3.Connection,
    run_id: int,
    *,
    exit_code: int | None = None,
    duration_ms: int | None = None,
    cost: float = 0.0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    transcript_path: str = "",
    result: dict[str, Any] | None = None,
    error: str | None = None,
    session_id: str = "",
) -> None:
    conn.execute(
        """UPDATE runs SET finished_at=?, exit_code=?, duration_ms=?, cost=?,
           input_tokens=?, output_tokens=?, transcript_path=?, result_json=?,
           error=?, session_id=COALESCE(NULLIF(?, ''), session_id)
           WHERE id=?""",
        (
            iso(),
            exit_code,
            int(duration_ms or 0),
            float(cost or 0),
            int(input_tokens or 0),
            int(output_tokens or 0),
            transcript_path,
            _dumps(result) if result is not None else None,
            (error or "")[:4000] or None,
            session_id,
            int(run_id),
        ),
    )
    conn.commit()


def log_event(
    conn: sqlite3.Connection,
    kind: str,
    data: dict[str, Any] | None = None,
    *,
    task_id: int | None = None,
    run_id: int | None = None,
) -> int:
    cursor = conn.execute(
        "INSERT INTO events (task_id, run_id, at, kind, data_json) VALUES (?, ?, ?, ?, ?)",
        (task_id, run_id, iso(), kind, _dumps(data or {})),
    )
    conn.commit()
    return int(cursor.lastrowid)


def add_artifact(
    conn: sqlite3.Connection,
    path: str | Path,
    kind: str,
    *,
    task_id: int | None = None,
    run_id: int | None = None,
) -> int:
    target = Path(path).expanduser()
    digest = ""
    size = None
    if target.is_file():
        raw = target.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        size = len(raw)
    cursor = conn.execute(
        """INSERT INTO artifacts (task_id, run_id, kind, path, sha256, bytes, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (task_id, run_id, kind, str(target), digest, size, iso()),
    )
    conn.commit()
    return int(cursor.lastrowid)


def task_events(conn: sqlite3.Connection, task_id: int, limit: int = 200) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM events WHERE task_id=? ORDER BY id DESC LIMIT ?",
        (int(task_id), max(1, limit)),
    ).fetchall()
    return [
        {**dict(row), "data": _loads(row["data_json"], {})}
        for row in reversed(rows)
    ]


def task_runs(conn: sqlite3.Connection, task_id: int) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM runs WHERE task_id=? ORDER BY id", (int(task_id),)
        ).fetchall()
    ]


# --------------------------------------------------------------------------
# Budget / stats
# --------------------------------------------------------------------------


def daily_usage(conn: sqlite3.Connection, day: datetime | None = None) -> dict[str, float]:
    moment = day or utc_now()
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    stamp = iso(start)
    row = conn.execute(
        """SELECT COUNT(*) AS runs, COALESCE(SUM(cost), 0) AS cost FROM runs
           WHERE started_at >= ?""",
        (stamp,),
    ).fetchone()
    return {"runs": float(row["runs"] or 0), "cost": float(row["cost"] or 0)}


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    counts = {
        row["status"]: int(row["n"])
        for row in conn.execute("SELECT status, COUNT(*) AS n FROM tasks GROUP BY status")
    }
    return {
        "tasks": counts,
        "pending": counts.get("queued", 0),
        "active": counts.get("leased", 0) + counts.get("running", 0),
        "today": daily_usage(conn),
    }
