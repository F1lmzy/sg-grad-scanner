"""Deterministic supervisor: the only thing cron runs.

A tick is cheap and bounded.  It recovers expired leases, checks budgets,
claims a small number of ready tasks, and spawns detached workers.  The
workers own the long model/browser turns; cron never waits for them.
"""

from __future__ import annotations

import fcntl
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import ledger
from .config import ROOT, AgentConfig


def _worker_name() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def _alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _lock_path(config: AgentConfig) -> Path:
    base = config.db_path.parent / "agent"
    base.mkdir(parents=True, exist_ok=True)
    return base / "supervisor.lock"


def _logs_dir(config: AgentConfig) -> Path:
    target = config.db_path.parent / "agent" / "logs"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _acquire_lock(config: AgentConfig):
    handle = open(_lock_path(config), "a+", encoding="utf-8")  # noqa: SIM115
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(f"{os.getpid()} {ledger.iso()}\n")
    handle.flush()
    return handle


def _release_lock(handle) -> None:
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def reap_dead_workers(conn, config: AgentConfig) -> list[dict[str, Any]]:
    """Recover tasks whose worker process disappeared before its lease expired."""
    rows = conn.execute(
        """SELECT * FROM tasks
           WHERE status IN ('leased','running') AND pid IS NOT NULL"""
    ).fetchall()
    reaped: list[dict[str, Any]] = []
    for raw in rows:
        row = ledger._row(raw) or {}
        pid = int(row.get("pid") or 0)
        if _alive(pid):
            continue
        token = str(row.get("lease_token") or "")
        if not token:
            continue
        irreversible = bool((row.get("payload") or {}).get("irreversible")) or str(
            row.get("kind") or ""
        ).endswith(("submit", "apply_submit"))
        try:
            if irreversible and row.get("status") == "running":
                ledger.finish(
                    conn,
                    int(row["id"]),
                    token,
                    "blocked",
                    error=(
                        f"worker pid {pid} disappeared during an irreversible step; "
                        "verify the receipt before requeue"
                    ),
                )
                state = "blocked"
            else:
                state = ledger.release(
                    conn,
                    int(row["id"]),
                    token,
                    f"worker pid {pid} disappeared",
                    retry_in_seconds=config.retry_backoff_seconds,
                    final_status="failed",
                )
        except ValueError:
            state = "unknown"
        ledger.log_event(
            conn,
            "supervisor.reaped",
            {"task_id": row["id"], "pid": pid, "state": state},
            task_id=int(row["id"]),
        )
        reaped.append({"task_id": row["id"], "pid": pid, "state": state})
    return reaped


def _spawn_worker(
    config: AgentConfig,
    task: dict[str, Any],
    *,
    config_path: str = "",
) -> dict[str, Any]:
    log_path = _logs_dir(config) / f"task-{int(task['id'])}-attempt-{int(task.get('attempts') or 1)}.log"
    command = [
        sys.executable,
        "-m",
        "jobscan.agent.worker",
        "--task-id",
        str(int(task["id"])),
        "--worker-id",
        str(task.get("lease_owner") or _worker_name()),
    ]
    if config_path:
        command.extend(["--config", str(config_path)])
    environment = os.environ.copy()
    # The worker re-reads the same configuration file.  Pointing it at the
    # database explicitly protects against a changed default in the parent.
    environment["JOBSCAN_AGENT_DB"] = str(config.db_path)
    # The lease token is a capability.  Pass it through the environment rather
    # than argv, where every local process can read it from /proc.
    environment["JOBSCAN_TASK_TOKEN"] = str(task["lease_token"])
    with open(log_path, "ab") as log:
        process = subprocess.Popen(
            command,
            cwd=str(ROOT),
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=environment,
        )
    return {"task_id": task["id"], "pid": process.pid, "log": str(log_path)}


def tick(
    config: AgentConfig,
    *,
    config_path: str = "",
    max_tasks: int | None = None,
    spawn: bool = True,
) -> dict[str, Any]:
    if not config.enabled:
        return {"status": "disabled", "reason": "agent.enabled is false"}
    lock = _acquire_lock(config)
    if lock is None:
        return {"status": "busy", "reason": "another supervisor tick holds the lock"}
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        reaped = reap_dead_workers(conn, config)
        recovered = ledger.recover_expired(conn)
        usage = ledger.daily_usage(conn)
        if usage["runs"] >= config.daily_task_limit:
            return {
                "status": "budget",
                "reason": f"daily task limit reached ({int(usage['runs'])}/{config.daily_task_limit})",
                "reaped": reaped,
                "recovered": recovered,
            }
        if config.daily_cost_limit and usage["cost"] >= config.daily_cost_limit:
            return {
                "status": "budget",
                "reason": f"daily cost limit reached ({usage['cost']:.2f}/{config.daily_cost_limit:.2f})",
                "reaped": reaped,
                "recovered": recovered,
            }

        active = int(
            conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE status IN ('leased','running')"
            ).fetchone()[0]
        )
        capacity = max(0, config.max_concurrent - active)
        limit = max_tasks if max_tasks is not None else config.max_tasks_per_tick
        limit = max(0, min(limit, capacity, config.daily_task_limit - int(usage["runs"])))
        started: list[dict[str, Any]] = []
        for _ in range(limit):
            task = ledger.claim_next(
                conn,
                _worker_name(),
                lease_seconds=config.lease_seconds,
            )
            if task is None:
                break
            try:
                if spawn:
                    info = _spawn_worker(config, task, config_path=config_path)
                    conn.execute(
                        "UPDATE tasks SET pid=?, updated_at=? WHERE id=?",
                        (info["pid"], ledger.iso(), int(task["id"])),
                    )
                    conn.commit()
                    ledger.log_event(
                        conn,
                        "supervisor.spawn",
                        {"pid": info["pid"], "log": info["log"]},
                        task_id=int(task["id"]),
                    )
                    started.append({**info, "kind": task["kind"]})
                else:
                    # Test/one-shot mode: run inline and return the result.
                    from .worker import run_task

                    result = run_task(
                        int(task["id"]),
                        str(task["lease_token"]),
                        config,
                        worker_id=str(task.get("lease_owner") or _worker_name()),
                    )
                    started.append({"task_id": task["id"], "result": result})
            except Exception as error:  # noqa: BLE001 - never leave a lease stranded
                ledger.release(
                    conn,
                    int(task["id"]),
                    str(task["lease_token"]),
                    f"supervisor could not start worker: {type(error).__name__}: {error}",
                    retry_in_seconds=config.retry_backoff_seconds,
                )
                raised = error
                started.append({"task_id": task["id"], "error": str(raised)[:500]})
        return {
            "status": "ok",
            "started": started,
            "reaped": reaped,
            "recovered": recovered,
            "active": active,
            "capacity": capacity,
            "usage": usage,
            "stats": ledger.stats(conn),
        }
    finally:
        conn.close()
        _release_lock(lock)


def status(config: AgentConfig, *, limit: int = 20) -> dict[str, Any]:
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        payload = ledger.stats(conn)
        payload["recent"] = [
            {
                key: task.get(key)
                for key in (
                    "id", "kind", "status", "attempts", "max_attempts",
                    "error", "created_at", "updated_at",
                )
            }
            for task in ledger.list_tasks(conn, limit=limit)
        ]
        payload["config"] = config.public()
        return payload
    finally:
        conn.close()
