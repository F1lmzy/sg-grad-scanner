"""Detached worker for one bounded agent task.

Cron starts ``supervisor.tick``, which spawns this module in a new session so a
long application can outlive the scheduler.  The worker owns one task lease,
heartbeats it, runs exactly one opencode turn, and commits through the task
handler's deterministic gates.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import sys
import threading
import traceback
from pathlib import Path
from typing import Any

from . import ledger
from .config import AgentConfig, load_config
from .handlers import TaskContext, get_handler
from .handlers.apply import PlanError
from .opencode import run_prompt as run_opencode_prompt


def _run_model_turn(
    prepared,
    config: AgentConfig,
    run_dir,
    *,
    kind: str,
    payload: dict[str, Any],
    task_id: int,
):
    """Run one bounded model turn through the configured runner.

    Both adapters return the same ``OpenCodeRun`` shape; the durable runner
    additionally receives the task payload (for the task-scoped tool env and
    the browse origin pinning) and the task id (for its stable requestId).
    """
    if config.runner == "pi-durable":
        from .durable_adapter import run_prompt as run_durable_prompt

        return run_durable_prompt(
            prepared.prompt,
            config=config,
            agent=prepared.agent or config.search_agent,
            run_dir=run_dir,
            session_id=prepared.session_id,
            model=prepared.model,
            timeout=config.timeout_seconds,
            payload=payload,
            task_id=task_id,
            kind=kind,
        )
    return run_opencode_prompt(
        prepared.prompt,
        config=config,
        agent=prepared.agent or config.search_agent,
        run_dir=run_dir,
        session_id=prepared.session_id,
        model=prepared.model,
        timeout=config.timeout_seconds,
        payload=payload,
        task_id=task_id,
        kind=kind,
    )


def _worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def _run_dir(config: AgentConfig, task: dict[str, Any], conn: sqlite3.Connection) -> Path:
    base = config.db_path.parent / "agent" / "runs"
    base.mkdir(parents=True, exist_ok=True)
    try:
        base.chmod(0o700)
    except OSError:
        pass
    # The run ordinal makes the directory unique across operator requeues: a
    # requeue resets `attempts`, so attempt numbers alone collide and would
    # overwrite a previous run's audit artifacts.
    run_number = 1 + len(ledger.task_runs(conn, int(task["id"])))
    target = base / (
        f"task-{int(task['id'])}-attempt-{int(task.get('attempts') or 1)}-run{run_number}"
    )
    target.mkdir(parents=True, exist_ok=True)
    return target


def _heartbeat_loop(
    task_id: int,
    token: str,
    config: AgentConfig,
    stop: threading.Event,
    lost: threading.Event,
) -> None:
    while not stop.wait(max(5, config.heartbeat_seconds)):
        try:
            # A dedicated connection per beat avoids sharing one sqlite3
            # connection (and its transaction state) across threads.
            beat_conn = ledger.connect(config.db_path)
            try:
                if not ledger.heartbeat(
                    beat_conn, task_id, token, lease_seconds=config.lease_seconds
                ):
                    lost.set()
                    return
            finally:
                beat_conn.close()
        except sqlite3.Error:
            # A transient lock failure must not stop the work; the next beat
            # will retry, and the supervisor's lease recovery is the backstop.
            continue


def run_task(
    task_id: int,
    token: str,
    config: AgentConfig,
    *,
    worker_id: str = "",
) -> dict[str, Any]:
    if not config.enabled:
        return {"status": "disabled"}
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    worker_id = worker_id or _worker_id()
    task = ledger.get_task(conn, task_id)
    if task is None:
        return {"status": "missing", "task_id": task_id}
    if task.get("lease_token") != token:
        return {"status": "lease_mismatch", "task_id": task_id}
    if task.get("status") not in {"leased", "running"}:
        return {"status": "not_running", "task_id": task_id, "state": task.get("status")}

    if not ledger.mark_running(
        conn, task_id, token, pid=os.getpid(), lease_seconds=config.lease_seconds
    ):
        return {"status": "lease_lost", "task_id": task_id}

    run_dir = _run_dir(config, task, conn)
    started = ledger.utc_now()
    run_id = ledger.start_run(
        conn,
        task_id,
        int(task.get("attempts") or 1),
        worker_id=worker_id,
        pid=os.getpid(),
        session_id=str(task.get("session_id") or ""),
    )
    ctx = TaskContext(
        config=config,
        conn=conn,
        task=task,
        run_dir=run_dir,
        run_id=run_id,
        lease_token=token,
    )
    ctx.log("worker.start", {"worker_id": worker_id, "run_dir": str(run_dir)})

    stop = threading.Event()
    lost = threading.Event()
    beat = threading.Thread(
        target=_heartbeat_loop,
        args=(task_id, token, config, stop, lost),
        name=f"heartbeat-{task_id}",
        daemon=True,
    )
    beat.start()
    run_recorded = False
    try:
        handler = get_handler(str(task["kind"]))
        prepared = handler.prepare(ctx)
        if prepared.skip_result is not None:
            ledger.finish(
                conn, task_id, token, "succeeded", result=prepared.skip_result
            )
            ctx.log("worker.skipped", prepared.skip_result)
            return {"status": "succeeded", "task_id": task_id, "result": prepared.skip_result}

        if lost.is_set():
            raise RuntimeError("lease was lost before the model turn started")
        # NOTE: do not pass a per-task application id through the environment.
        # opencode may reuse an MCP server process across sessions, which would
        # make a shared scope variable leak between workers.  The durable runner
        # scopes per tool-call process instead (see durable_adapter), so the
        # same caveat does not apply there; task scoping for opencode stays in
        # the prompt and in the handler that knows the queue row.
        run = _run_model_turn(
            prepared,
            config,
            run_dir,
            kind=str(task["kind"]),
            payload=ctx.payload,
            task_id=ctx.task_id,
        )
        ledger.finish_run(
            conn,
            run_id,
            exit_code=run.exit_code,
            duration_ms=run.duration_ms,
            cost=run.cost,
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            transcript_path=run.transcript_path,
            result={"summary": run.summary()},
            error=run.error,
            session_id=run.session_id,
        )
        run_recorded = True
        ledger.set_session(conn, task_id, token, run.session_id)
        ctx.log("opencode.finish", run.summary())
        if run.dry_run:
            result = {
                "status": "dry_run",
                "prompt_path": run.prompt_path,
                "session_id": run.session_id,
            }
            ledger.finish(conn, task_id, token, "succeeded", result=result)
            return {"status": "succeeded", "task_id": task_id, "result": result}
        if not run.ok:
            raise RuntimeError(run.error or "opencode run failed")

        result = handler.apply(ctx, run)
        if isinstance(result, dict) and result.get("status") == "lease_lost":
            raise RuntimeError("task lease expired before the result was committed")
        if lost.is_set():
            # The work may be complete, but the lease belongs to another
            # worker now.  Never overwrite its result.
            raise RuntimeError("lease was lost before the result was committed")
        ledger.finish(
            conn,
            task_id,
            token,
            "succeeded",
            result=result,
            session_id=run.session_id,
        )
        ctx.log("worker.succeeded", {"status": result.get("status", "ok")})
        return {"status": "succeeded", "task_id": task_id, "result": result}
    except PlanError as error:
        if not run_recorded:
            try:
                ledger.finish_run(conn, run_id, error=str(error)[:1500])
            except Exception as record_error:  # noqa: BLE001 - preserve the original failure
                print(f"could not record failed run: {record_error}", file=sys.stderr)
        message = str(error)[:1500]
        ledger.finish(conn, task_id, token, "blocked", error=message)
        ctx.log("worker.blocked", {"error": message})
        return {"status": "blocked", "task_id": task_id, "error": message}
    except Exception as error:  # noqa: BLE001 - the ledger is the error boundary
        if not run_recorded:
            try:
                ledger.finish_run(conn, run_id, error=f"{type(error).__name__}: {error}"[:1500])
            except Exception as record_error:  # noqa: BLE001 - preserve the original failure
                print(f"could not record failed run: {record_error}", file=sys.stderr)
        message = f"{type(error).__name__}: {error}"[:2000]
        detail = traceback.format_exc()[-4000:]
        ctx.log("worker.failed", {"error": message, "traceback": detail})
        try:
            state = ledger.release(
                conn,
                task_id,
                token,
                message,
                retry_in_seconds=config.retry_backoff_seconds,
                final_status="failed",
            )
        except ValueError:
            state = "unknown"
        return {"status": state, "task_id": task_id, "error": message}
    finally:
        stop.set()
        elapsed = int((ledger.utc_now() - started).total_seconds() * 1000)
        ctx.log("worker.stop", {"duration_ms": elapsed})
        beat.join(timeout=2)
        conn.close()


def main(argv: list[str] | None = None) -> int:
    from .config import apply_env_file

    apply_env_file()
    parser = argparse.ArgumentParser(description="run one agent task")
    parser.add_argument("--task-id", type=int, required=True)
    parser.add_argument(
        "--token",
        default=os.environ.get("JOBSCAN_TASK_TOKEN", ""),
        help="lease token (defaults to JOBSCAN_TASK_TOKEN)",
    )
    parser.add_argument("--config", default="")
    parser.add_argument("--worker-id", default="")
    args = parser.parse_args(argv)
    if not args.token:
        parser.error("--token or JOBSCAN_TASK_TOKEN is required")
    config = load_config(args.config or None)
    result = run_task(args.task_id, args.token, config, worker_id=args.worker_id)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0 if result.get("status") in {"succeeded", "blocked", "disabled"} else 1


if __name__ == "__main__":
    sys.exit(main())
