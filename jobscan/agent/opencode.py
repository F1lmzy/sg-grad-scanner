"""Thin, testable adapter around ``opencode run --format json``.

The adapter does not know anything about job search or applications.  It runs
one bounded turn, captures the JSON event stream, and returns the final text
plus telemetry.  That keeps the orchestration logic independent of the model
provider and makes it possible to test the whole control plane with a fake
``opencode`` binary.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import ROOT, AgentConfig


@dataclass
class OpenCodeRun:
    ok: bool
    session_id: str = ""
    text: str = ""
    final_text: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    cost: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    exit_code: int = -1
    duration_ms: int = 0
    error: str = ""
    stdout_path: str = ""
    stderr_path: str = ""
    transcript_path: str = ""
    prompt_path: str = ""
    dry_run: bool = False

    def summary(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "session_id": self.session_id,
            "cost": round(self.cost, 6),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "duration_ms": self.duration_ms,
            "exit_code": self.exit_code,
            "error": self.error[:500],
            "final_chars": len(self.final_text),
            "tool_calls": sum(1 for event in self.events if event.get("type") == "tool_use"),
            "dry_run": self.dry_run,
        }


def binary_available(binary: str) -> bool:
    if not binary:
        return False
    path = Path(binary).expanduser()
    if path.is_file():
        return os.access(path, os.X_OK)
    return shutil.which(binary) is not None


def build_command(
    config: AgentConfig,
    *,
    agent: str,
    prompt: str,
    session_id: str = "",
    model: str = "",
) -> list[str]:
    command = [
        config.opencode_bin,
        "run",
        "--format",
        "json",
        "--auto",
        "--agent",
        agent,
    ]
    selected_model = model or config.model
    if selected_model:
        command.extend(["--model", selected_model])
    if session_id:
        command.extend(["--session", session_id])
    if config.standalone:
        command.append("--standalone")
    command.extend(config.extra_args)
    command.append(prompt)
    return command


def _clean(value: Any, limit: int = 400) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def _event_record(event: dict[str, Any]) -> dict[str, Any]:
    """Reduce one opencode event to the audit-relevant fields."""
    kind = str(event.get("type") or "")
    part = event.get("part") if isinstance(event.get("part"), dict) else {}
    record: dict[str, Any] = {
        "type": kind,
        "session_id": str(event.get("sessionID") or ""),
        "timestamp": event.get("timestamp"),
    }
    if kind == "text":
        record["text"] = str(part.get("text") or "")[:8000]
    elif kind == "tool_use":
        state = part.get("state") if isinstance(part.get("state"), dict) else {}
        record.update(
            {
                "tool": str(part.get("tool") or ""),
                "status": str(state.get("status") or ""),
                "input": _clean(json.dumps(state.get("input") or {}, sort_keys=True), 1200),
                "output": _clean(state.get("output"), 1200),
            }
        )
    elif kind in {"step_finish", "step_start"}:
        record["reason"] = str(part.get("reason") or "")
        record["cost"] = float(part.get("cost") or 0.0)
        tokens = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
        record["tokens"] = {
            "input": int(tokens.get("input") or 0),
            "output": int(tokens.get("output") or 0),
        }
    elif kind == "error":
        error = event.get("error") if isinstance(event.get("error"), dict) else {}
        record["error"] = _clean(error.get("message") or error, 1200)
    return record


def parse_event_stream(stdout: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    records: list[dict[str, Any]] = []
    session_id = ""
    texts: list[str] = []
    cost = 0.0
    input_tokens = 0
    output_tokens = 0
    error = ""
    for line in str(stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        record = _event_record(payload)
        if record["session_id"]:
            session_id = record["session_id"]
        if record["type"] == "text" and record.get("text"):
            texts.append(record["text"])
        if record["type"] == "step_finish":
            cost += float(record.get("cost") or 0.0)
            tokens = record.get("tokens") or {}
            input_tokens += int(tokens.get("input") or 0)
            output_tokens += int(tokens.get("output") or 0)
        if record["type"] == "error" and record.get("error"):
            error = record["error"]
        records.append(record)
    final_text = texts[-1] if texts else ""
    return records, {
        "session_id": session_id,
        "text": "\n".join(texts),
        "final_text": final_text,
        "cost": cost,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "error": error,
    }


def extract_json_object(text: str, *, preferred_keys: tuple[str, ...] = ()) -> dict[str, Any] | None:
    """Find the last useful JSON object in a model response.

    Fenced blocks win, then balanced objects.  ``preferred_keys`` only breaks
    ties: a response may contain a small tool-shaped object after the real
    answer, so the caller can say which keys matter.
    """
    body = str(text or "").strip()
    if not body:
        return None
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", body, flags=re.DOTALL | re.IGNORECASE)
    candidates: list[dict[str, Any]] = []
    for block in fenced:
        try:
            value = json.loads(block)
        except ValueError:
            continue
        if isinstance(value, dict):
            candidates.append(value)

    decoder = json.JSONDecoder()
    position = 0
    while position < len(body):
        start = body.find("{", position)
        if start < 0:
            break
        try:
            value, end = decoder.raw_decode(body, start)
        except ValueError:
            position = start + 1
            continue
        if isinstance(value, dict):
            candidates.append(value)
        position = max(end, start + 1)

    if not candidates:
        return None
    if preferred_keys:
        for candidate in reversed(candidates):
            if any(key in candidate for key in preferred_keys):
                return candidate
    return candidates[-1]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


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
    """Run one opencode turn and capture its event stream.

    The caller owns the run directory; the adapter writes ``prompt.txt``,
    ``transcript.jsonl`` and ``stdout.jsonl`` there so a failed attempt can be
    replayed without another model call.  ``payload``/``task_id``/``kind`` keep
    the signature at parity with the durable adapter; opencode ignores them
    (its MCP surface cannot be per-task scoped; see worker.py).
    """
    directory = Path(run_dir)
    directory.mkdir(parents=True, exist_ok=True)
    prompt_path = directory / "prompt.txt"
    transcript_path = directory / "transcript.jsonl"
    stdout_path = directory / "stdout.jsonl"
    stderr_path = directory / "stderr.txt"
    _write(prompt_path, prompt)

    if len(prompt) > config.max_prompt_chars:
        return OpenCodeRun(
            ok=False,
            error=f"prompt is {len(prompt)} chars, limit is {config.max_prompt_chars}",
            prompt_path=str(prompt_path),
        )
    if not binary_available(config.opencode_bin):
        return OpenCodeRun(
            ok=False,
            error=f"opencode binary not found: {config.opencode_bin}",
            prompt_path=str(prompt_path),
        )
    if config.dry_run:
        _write(
            transcript_path,
            json.dumps({"type": "dry_run", "agent": agent, "session_id": session_id}) + "\n",
        )
        return OpenCodeRun(
            ok=True,
            session_id=session_id,
            final_text="",
            text="",
            events=[{"type": "dry_run", "agent": agent}],
            prompt_path=str(prompt_path),
            transcript_path=str(transcript_path),
            dry_run=True,
        )

    command = build_command(
        config,
        agent=agent,
        prompt=prompt,
        session_id=session_id,
        model=model,
    )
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
    _write(stdout_path, stdout or "")
    _write(stderr_path, stderr or "")
    records, parsed = parse_event_stream(stdout or "")
    _write(
        transcript_path,
        "\n".join(json.dumps(item, sort_keys=True) for item in records)
        + ("\n" if records else ""),
    )
    error = str(parsed.get("error") or "")
    if timed_out:
        error = f"timed out after {timeout or config.timeout_seconds}s"
    elif exit_code != 0 and not error:
        error = _clean(stderr or stdout or f"opencode exited {exit_code}", 1500)
    return OpenCodeRun(
        ok=not timed_out and exit_code == 0 and not error,
        session_id=str(parsed.get("session_id") or session_id),
        text=str(parsed.get("text") or ""),
        final_text=str(parsed.get("final_text") or ""),
        events=records,
        cost=float(parsed.get("cost") or 0.0),
        input_tokens=int(parsed.get("input_tokens") or 0),
        output_tokens=int(parsed.get("output_tokens") or 0),
        exit_code=exit_code,
        duration_ms=duration_ms,
        error=error[:4000],
        stdout_path=str(stdout_path),
        stderr_path=str(stderr_path),
        transcript_path=str(transcript_path),
        prompt_path=str(prompt_path),
    )
