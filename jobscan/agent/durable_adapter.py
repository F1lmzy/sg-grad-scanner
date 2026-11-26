"""Adapter that runs one bounded model turn through the pi-durable worker.

Mirrors :func:`jobscan.agent.opencode.run_prompt` — same arguments, same
:class:`OpenCodeRun` result — so ``worker.py`` and the handlers do not care
which runtime executed the turn.  The durable worker is a Node process
(``jobscan/agent/durable/worker.mjs``) hosting ``@earendil-works/pi-durable``;

* one conversation per ledger task, reused across attempts via the ledger's
  ``session_id`` (the conversation id), so a killed worker resumes the same
  durable turn instead of paying for a fresh one;
* a stable ``requestId`` (task id + operator turn) so a crash never submits the
  prompt twice;
* tool calls bridged one-process-per-call to ``jobscan.agent.durable_tools``,
  task-scoped via ``JOBSCAN_TASK_APPLICATION_ID`` in code, not prompts;
* the browse session pinned to the queued job's origin allowlist, created by
  this adapter before the model turn, enforced by the browse relay.

The Python ledger stays the sole scheduling/audit authority; pi-durable's own
SQLite file is derived, per-turn state.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any

from ..apply import queue as apply_queue
from .config import ROOT, AgentConfig
from .opencode import OpenCodeRun


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _node_available(binary: str) -> bool:
    if not binary:
        return False
    path = Path(binary).expanduser()
    if path.is_file():
        return os.access(path, os.X_OK)
    return shutil.which(binary) is not None


def _worker_script(config: AgentConfig) -> Path:
    return config.durable.package_dir / "worker.mjs"


def _origin(url: str | None) -> str:
    try:
        parts = urllib.parse.urlsplit(str(url or ""))
        if not parts.hostname:
            return ""
        scheme = parts.scheme.lower() or "https"
        return f"{scheme}://{parts.hostname.lower()}"
    except ValueError:
        return ""


def _allowed_origins(config: AgentConfig, payload: dict[str, Any]) -> list[str]:
    """Pin the browse session to the queued job's own origins.

    The model never chooses the allowlist for an apply task; the adapter reads
    the queue row and passes the origins to the worker, which creates the
    session before the turn starts.
    """
    job = None
    application_id = int(payload.get("application_id") or 0)
    if application_id:
        try:
            job = apply_queue.get_job(application_id, db_path=str(config.apply_db))
        except Exception:  # noqa: BLE001 - a missing row disables browse pinning, not the task
            job = None
    if job is None:
        return []
    origins: list[str] = []
    for url in (job.get("url"), job.get("apply_url")):
        origin = _origin(url)
        if origin and origin not in origins:
            origins.append(origin)
    return origins[:4]


def build_manifest(
    *,
    config: AgentConfig,
    agent: str,
    prompt_path: Path,
    run_dir: Path,
    session_id: str = "",
    model: str = "",
    payload: dict[str, Any] | None = None,
    task_id: int = 0,
    kind: str = "",
) -> dict[str, Any]:
    payload = payload or {}
    selected_model = str(model or config.durable.model or "").strip()
    if not selected_model:
        raise ValueError(
            "durable runner is selected but durable.model is not configured in config/agent.json"
        )
    provider = str(config.durable.provider or "").strip()
    if not provider:
        raise ValueError("durable runner is selected but durable.provider is not configured")
    task_kind = str(kind or ("apply" if agent == config.apply_agent else "search")).strip()
    turn = int(payload.get("turn") or 1)
    request_id = f"task:{task_id}:t{turn}" if task_id else f"{task_kind}:adhoc:{int(time.time())}"

    application_id = int(payload.get("application_id") or 0)
    tool_env: dict[str, str] = {}
    if application_id:
        # Per-process task scoping: the durable worker spawns one Python process
        # per tool call, so this finally enforces the application scope in code.
        tool_env["JOBSCAN_TASK_APPLICATION_ID"] = str(application_id)

    origins = _allowed_origins(config, payload)
    browse_enabled = bool(config.durable.browse_enabled)
    pinned = task_kind == "apply" and bool(origins)
    session = f"jobscan-{task_kind}-{application_id or task_id or 'adhoc'}"

    return {
        "kind": task_kind,
        "root": str(ROOT),
        "run_dir": str(run_dir),
        "prompt_path": str(prompt_path),
        "request_id": request_id,
        "conversation_id": str(session_id or ""),
        "db_path": str(config.durable.db_path),
        "model": {"provider": provider, "model_id": selected_model},
        "agent_name": agent,
        "python_bin": "python3",
        "durable_tools_module": "jobscan.agent.durable_tools",
        "tool_env": tool_env,
        "tool_timeout_seconds": config.durable.tool_timeout_seconds,
        "node_bin": config.durable.node_bin,
        "browse": {
            "enabled": browse_enabled and bool(config.durable.browse_cli.is_file()),
            "cli": str(config.durable.browse_cli),
            "session": session,
            "allowed_origins": origins,
            "pinned": pinned,
            "execute_timeout_seconds": config.durable.browse_execute_timeout_seconds,
        },
    }


def run_prompt(
    prompt: str,
    *,
    config: AgentConfig,
    agent: str,
    run_dir: str | Path,
    session_id: str = "",
    model: str = "",
    timeout: int | None = None,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    task_id: int = 0,
    kind: str = "",
) -> OpenCodeRun:
    """Run one pi-durable turn and capture its result.

    The caller owns the run directory; this adapter writes ``prompt.txt``,
    ``manifest.json`` and references the worker's ``transcript.jsonl`` there so
    a failed attempt is replayable without another model call.
    """
    directory = Path(run_dir)
    directory.mkdir(parents=True, exist_ok=True)
    prompt_path = directory / "prompt.txt"
    _write(prompt_path, prompt)
    transcript_path = directory / "transcript.jsonl"

    if len(prompt) > config.max_prompt_chars:
        return OpenCodeRun(
            ok=False,
            error=f"prompt is {len(prompt)} chars, limit is {config.max_prompt_chars}",
            prompt_path=str(prompt_path),
        )
    if not _node_available(config.durable.node_bin):
        return OpenCodeRun(
            ok=False,
            error=f"node binary not found: {config.durable.node_bin}",
            prompt_path=str(prompt_path),
        )
    worker = _worker_script(config)
    if not worker.is_file():
        return OpenCodeRun(
            ok=False,
            error=f"pi-durable worker is not installed: {worker} (run make durable-setup)",
            prompt_path=str(prompt_path),
        )
    if config.dry_run:
        manifest = build_manifest(
            config=config,
            agent=agent,
            prompt_path=prompt_path,
            run_dir=directory,
            session_id=session_id,
            model=model,
            payload=payload,
            task_id=task_id,
            kind=kind,
        )
        manifest_path = directory / "manifest.json"
        _write(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        return OpenCodeRun(
            ok=True,
            session_id=session_id,
            final_text="",
            text="",
            events=[{"type": "dry_run", "agent": agent, "runner": "pi-durable"}],
            prompt_path=str(prompt_path),
            transcript_path=str(manifest_path),
            dry_run=True,
        )

    try:
        manifest = build_manifest(
            config=config,
            agent=agent,
            prompt_path=prompt_path,
            run_dir=directory,
            session_id=session_id,
            model=model,
            payload=payload,
            task_id=task_id,
            kind=kind,
        )
    except ValueError as error:
        return OpenCodeRun(ok=False, error=str(error), prompt_path=str(prompt_path))
    manifest_path = directory / "manifest.json"
    _write(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    command = [config.durable.node_bin, str(worker), "--manifest", str(manifest_path)]
    started = time.monotonic()
    timed_out = False
    stdout = ""
    stderr = ""
    exit_code = -1
    process: subprocess.Popen[str] | None = None
    try:
        process = subprocess.Popen(
            command,
            cwd=str(cwd or ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            env={**os.environ, **(env or {})},
        )
        try:
            stdout, stderr = process.communicate(timeout=timeout or config.timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                process.kill()
            stdout, stderr = process.communicate()
        exit_code = int(process.returncode if process.returncode is not None else -1)
    except OSError as error:
        stderr = str(error)
    finally:
        if process is not None and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                process.kill()

    duration_ms = int((time.monotonic() - started) * 1000)
    parsed: dict[str, Any] = {}
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            candidate = json.loads(line)
        except ValueError:
            continue
        if isinstance(candidate, dict) and "ok" in candidate:
            parsed = candidate
            break
    if stdout:
        _write(directory / "worker.stdout.txt", stdout)
    if stderr:
        _write(directory / "worker.stderr.txt", stderr)

    error = str(parsed.get("error") or "")
    if timed_out:
        error = f"timed out after {timeout or config.timeout_seconds}s"
    elif exit_code != 0 and not parsed:
        error = (stderr or stdout or f"durable worker exited {exit_code}").strip()[-1500:]
    return OpenCodeRun(
        ok=not timed_out and bool(parsed.get("ok")) and not error,
        session_id=str(parsed.get("session_id") or session_id),
        text=str(parsed.get("final_text") or ""),
        final_text=str(parsed.get("final_text") or ""),
        events=[{"type": "runner", "runner": "pi-durable", "reports": parsed.get("reports") or []}],
        cost=float(parsed.get("cost") or 0.0),
        input_tokens=int(parsed.get("input_tokens") or 0),
        output_tokens=int(parsed.get("output_tokens") or 0),
        exit_code=exit_code,
        duration_ms=duration_ms,
        error=error[:4000],
        stdout_path=str(directory / "worker.stdout.txt") if stdout else "",
        transcript_path=str(transcript_path),
        prompt_path=str(prompt_path),
    )
