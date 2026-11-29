"""CLI for the agentic control plane.

Examples:
    python3 -m jobscan.agent init
    python3 -m jobscan.agent enqueue-search --limit 12
    python3 -m jobscan.agent enqueue-search --discover
    python3 -m jobscan.agent tick --max-tasks 2
    python3 -m jobscan.agent status
    python3 -m jobscan.agent doctor
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import ledger
from .config import ROOT, AgentConfig, ConfigError, apply_env_file, load_config
from .handlers.search import _pending_leads
from .opencode import binary_available
from .supervisor import status as supervisor_status
from .supervisor import tick as supervisor_tick


def _print(payload: Any, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True, default=str))
    else:
        print(json.dumps(payload, indent=2, sort_keys=True, default=str))


def _config(args) -> AgentConfig:
    return load_config(getattr(args, "config", "") or None)


def cmd_init(args) -> int:
    config = _config(args)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    conn.close()
    print(f"agent ledger: {config.db_path}")
    print(f"scan db:     {config.scan_db}")
    print(f"apply db:    {config.apply_db}")
    print(f"opencode:    {config.opencode_bin} ({'found' if binary_available(config.opencode_bin) else 'missing'})")
    return 0


def cmd_tick(args) -> int:
    config = _config(args)
    if getattr(args, "dry_run", False):
        config = config.with_overrides(dry_run=True)
    try:
        result = supervisor_tick(
            config,
            config_path=str(getattr(args, "config", "") or ""),
            max_tasks=args.max_tasks,
            spawn=not args.no_spawn,
        )
    except ConfigError as error:
        print(f"config: {error}", file=sys.stderr)
        return 2
    _print(result, args.json)
    return 0 if result.get("status") in {"ok", "busy", "budget", "disabled"} else 1


def cmd_status(args) -> int:
    config = _config(args)
    payload = supervisor_status(config, limit=args.limit)
    if args.json:
        _print(payload, True)
        return 0
    tasks = payload.get("tasks") or {}
    usage = payload.get("today") or {}
    print(f"agent: {'enabled' if config.enabled else 'disabled'}  db={config.db_path}")
    print(
        "tasks: "
        + "  ".join(f"{key}={value}" for key, value in sorted(tasks.items()))
    )
    print(f"today: runs={int(usage.get('runs', 0))} cost=${float(usage.get('cost', 0)):.4f}")
    recent = payload.get("recent") or []
    if recent:
        print("\nrecent:")
        for task in recent[: args.limit]:
            print(
                f"  {task['id']:>4}  {task['status']:<10} {task['kind']:<8} "
                f"attempt {task.get('attempts')}/{task.get('max_attempts')}  "
                f"{(task.get('error') or '')[:80]}"
            )
    return 0


def cmd_tasks(args) -> int:
    config = _config(args)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        rows = ledger.list_tasks(conn, status=args.status or None, kind=args.kind or None, limit=args.limit)
    finally:
        conn.close()
    if args.json:
        _print(rows, True)
        return 0
    for task in rows:
        print(
            f"{task['id']:>5}  {task['status']:<10} {task['kind']:<8} "
            f"{task.get('attempts')}/{task.get('max_attempts')}  "
            f"{(task.get('error') or '')[:100]}"
        )
    return 0


def cmd_show(args) -> int:
    config = _config(args)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        task = ledger.get_task(conn, args.id)
        if task is None:
            print(f"task {args.id} not found", file=sys.stderr)
            return 1
        payload = {
            "task": task,
            "runs": ledger.task_runs(conn, args.id),
            "events": ledger.task_events(conn, args.id, limit=args.limit),
        }
    finally:
        conn.close()
    _print(payload, True)
    return 0


def cmd_cancel(args) -> int:
    config = _config(args)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        ok = ledger.cancel(conn, args.id, args.reason)
    finally:
        conn.close()
    print(json.dumps({"cancelled": ok, "id": args.id}))
    return 0 if ok else 1


def cmd_enqueue_search(args) -> int:
    config = _config(args)
    if not config.search.enabled:
        print("search agent is disabled in config/agent.json", file=sys.stderr)
        return 2
    leads = _pending_leads(config.scan_db, args.limit)
    wanted = {str(item) for item in (args.lead_key or []) if str(item)}
    if wanted:
        leads = [lead for lead in leads if str(lead.get("lead_key")) in wanted]
    compact = [
        {
            "lead_key": str(item.get("lead_key") or ""),
            "company": str(item.get("company") or ""),
            "title": str(item.get("title") or ""),
            "location": str(item.get("location") or ""),
            "url": str(item.get("url") or ""),
            "ats_source": str(item.get("ats_source") or ""),
        }
        for item in leads
    ]
    if not compact and not args.discover:
        print(json.dumps({"enqueued": 0, "reason": "no unresolved leads"}))
        return 0
    if args.discover:
        # Browser-led discovery runs even with an empty lead queue; one task
        # per day is idempotent, so a repeated cron tick cannot double it.
        dedupe = f"search-discover:{time.strftime('%Y-%m-%d')}"
        task_payload = {
            "mode": "discover",
            "leads": compact,
            "titles": list(config.search.titles),
            "max_proposals": config.search.max_proposals,
            "max_searches": config.search.max_searches,
        }
    else:
        digest = hashlib.sha1(
            "|".join(sorted(item["lead_key"] for item in compact)).encode("utf-8")
        ).hexdigest()[:12]
        dedupe = f"search:{time.strftime('%Y-%m-%d')}:{digest}"
        task_payload = {
            "leads": compact,
            "titles": list(config.search.titles),
            "max_proposals": config.search.max_proposals,
        }
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        task = ledger.enqueue(
            conn,
            "search",
            dedupe,
            task_payload,
            priority=50,
            max_attempts=config.max_attempts,
        )
    finally:
        conn.close()
    print(
        json.dumps(
            {
                "enqueued": 1 if task.get("status") == "queued" else 0,
                "task_id": task.get("id"),
                "status": task.get("status"),
                "mode": task_payload.get("mode", "resolve"),
                "leads": len(compact),
            },
            indent=2,
        )
    )
    return 0


def _apply_daily_count(config: AgentConfig) -> int:
    try:
        conn = sqlite3.connect(str(config.apply_db))
        try:
            today = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime())
            row = conn.execute(
                """SELECT COUNT(*) FROM applications
                   WHERE (submitted_at >= ? OR discovered_at >= ?)
                     AND status NOT IN ('skipped','expired')""",
                (today, today),
            ).fetchone()
            return int(row[0] or 0)
        finally:
            conn.close()
    except sqlite3.Error:
        return 0


def cmd_enqueue_apply(args) -> int:
    config = _config(args)
    if not config.apply.enabled:
        print("apply agent is disabled in config/agent.json", file=sys.stderr)
        return 2
    from ..apply import queue as apply_queue

    if args.id:
        rows = [apply_queue.get_job(args.id, db_path=str(config.apply_db))]
    else:
        rows = apply_queue.list_jobs(db_path=str(config.apply_db), status=None)
    rows = [
        row for row in rows
        if row and str(row.get("status")) in {"pending", "retry"}
    ]
    rows.sort(key=lambda row: (-float(row.get("match_score") or 0), int(row["id"])))
    if not rows:
        print(json.dumps({"enqueued": 0, "reason": "no pending applications"}))
        return 0
    already = _apply_daily_count(config)
    remaining = max(0, config.apply.max_per_day - already)
    rows = rows[: min(args.limit, remaining)] if remaining else []
    if not rows:
        print(
            json.dumps(
                {
                    "enqueued": 0,
                    "reason": f"daily application cap reached ({already}/{config.apply.max_per_day})",
                }
            )
        )
        return 0
    step = max(0, int(getattr(args, "step", 0) or 0))
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    enqueued = []
    try:
        for row in rows:
            key = f"apply:{row['id']}" if step == 0 else f"apply:{row['id']}:s{step}"
            existing = ledger.get_task_by_key(conn, "apply", key)
            requeue = False
            turn = int(((existing or {}).get("payload") or {}).get("turn") or 1)
            if existing and existing.get("status") in ledger.TERMINAL_STATUSES:
                previous = existing.get("result") or {}
                # A human may have requeued a needs_review row.  Re-run only
                # that case; failed/blocked tasks stay put for an operator.
                requeue = previous.get("status") in {"needs_review", "skipped"}
                if requeue:
                    # A fresh operator turn gets a fresh durable requestId, so
                    # the pi-durable conversation cannot return the old answer.
                    turn += 1
            task = ledger.enqueue(
                conn,
                "apply",
                key,
                {
                    "application_id": int(row["id"]),
                    "mode": config.apply.mode,
                    "step_index": step,
                    "turn": turn,
                },
                priority=int(float(row.get("match_score") or 0) * 100),
                max_attempts=config.max_attempts,
                requeue=requeue,
            )
            enqueued.append(
                {"task_id": task.get("id"), "application_id": row["id"], "status": task.get("status")}
            )
    finally:
        conn.close()
    print(json.dumps({"enqueued": len([item for item in enqueued if item["status"] == "queued"]), "tasks": enqueued}, indent=2))
    return 0


def cmd_approve_plan(args) -> int:
    """Execute a reviewed plan: fill preview by default, --submit files it."""
    from . import approve

    config = _config(args)
    result = approve.execute_approved_plan(
        config,
        int(args.id),
        plan_path=args.plan or None,
        submit=bool(args.submit),
    )
    _print(result, args.json)
    return 0 if result.get("ok") else 1


def cmd_verify_receipt(args) -> int:
    """Complete a crashed submission from recorded evidence, without clicking."""
    from ..apply import queue as apply_queue

    evidence_path = Path(args.evidence)
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(json.dumps({"ok": False, "error": f"evidence file is unreadable: {error}"}), file=sys.stderr)
        return 2
    try:
        result = apply_queue.confirm_recorded_submission(
            int(args.id), evidence, db_path=str(_config(args).apply_db)
        )
    except ValueError as error:
        print(json.dumps({"ok": False, "error": str(error)}, indent=2))
        return 1
    print(json.dumps({"ok": True, **result}, indent=2))
    return 0


def cmd_doctor(args) -> int:
    config = _config(args)
    checks: dict[str, Any] = {}
    errors: list[str] = []
    warnings: list[str] = []
    checks["opencode"] = config.opencode_bin if binary_available(config.opencode_bin) else ""
    if not checks["opencode"]:
        errors.append(f"opencode binary not found: {config.opencode_bin}")
    opencode_config = ROOT / "opencode.json"
    checks["opencode_json"] = opencode_config.is_file()
    if opencode_config.is_file():
        try:
            generated = json.loads(opencode_config.read_text(encoding="utf-8"))
            agents = generated.get("agent") or {}
            checks["opencode_agents"] = sorted(agents) if isinstance(agents, dict) else []
        except ValueError:
            checks["opencode_agents"] = []
            errors.append("opencode.json is not valid JSON")
    else:
        warnings.append("opencode.json is missing; run `make agent-opencode`")
    browse_cli = str(config.durable.browse_cli)
    checks["browse_cli"] = browse_cli if Path(browse_cli).is_file() else ""
    if not checks["browse_cli"]:
        warnings.append("browse CLI not found; browser tools will be unavailable")
    else:
        try:
            status = subprocess.run(
                [shutil.which("node") or "node", browse_cli, "status", "--json"],
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            payload = json.loads(status.stdout or "{}")
            connected = bool((payload.get("extension") or {}).get("connected"))
            checks["browse_connected"] = connected
            if not connected:
                warnings.append(
                    "browse extension is disconnected: open the paired browser "
                    "profile and enable the extension before relying on browser tasks"
                )
        except (OSError, ValueError, subprocess.TimeoutExpired):
            checks["browse_connected"] = False
            warnings.append("could not read browse status")
    checks["scan_db"] = config.scan_db.is_file()
    checks["apply_db"] = config.apply_db.is_file()
    checks["policy"] = config.policy.is_file()
    checks["profile"] = config.profile.is_file()
    checks["prompt_search"] = (ROOT / "prompts" / "agent" / "search.md").is_file()
    checks["prompt_apply"] = (ROOT / "prompts" / "agent" / "apply.md").is_file()
    for key in ("policy", "profile", "prompt_search", "prompt_apply"):
        if not checks[key]:
            errors.append(f"missing {key}")
    try:
        conn = ledger.connect(config.db_path)
        ledger.init_schema(conn)
        checks["ledger"] = ledger.stats(conn)
        conn.close()
    except sqlite3.Error as error:
        errors.append(f"ledger is unusable: {error}")
    checks["apply_enabled"] = config.apply.enabled
    checks["apply_submit"] = config.apply.submit
    if config.apply.submit:
        warnings.append("apply.submit is enabled: the orchestrator may file applications")

    # --- durable runner (pi-durable) -------------------------------------
    checks["runner"] = config.runner
    # main() applies .env before any command; report the file's presence and
    # which known secret names are actually in the environment (names only).
    checks["env_file"] = (ROOT / ".env").is_file()
    checks["env_keys_present"] = [
        name for name in ("OPENCODE_API_KEY",) if name in os.environ
    ]
    checks["node_bin"] = config.durable.node_bin if binary_available(config.durable.node_bin) else ""
    if not checks["node_bin"]:
        errors.append(f"node binary not found: {config.durable.node_bin}")
    checks["durable_worker"] = (config.durable.package_dir / "worker.mjs").is_file()
    checks["durable_installed"] = (
        config.durable.package_dir / "node_modules" / "@earendil-works" / "pi-durable" / "package.json"
    ).is_file()
    if not checks["durable_installed"]:
        warnings.append("pi-durable is not installed; run `make durable-setup`")
    checks["durable_db_dir"] = config.durable.db_path.parent.is_dir() or config.durable.db_path.parent.parent.is_dir()
    checks["durable_provider"] = config.durable.provider
    checks["durable_model"] = config.durable.model
    if config.runner == "pi-durable":
        if not checks["durable_worker"] or not checks["durable_installed"]:
            errors.append("runner=pi-durable but the durable worker is not installed")
        if not config.durable.provider or not config.durable.model:
            errors.append("runner=pi-durable requires durable.provider and durable.model")
    if config.durable.provider == "opencode-go" and not os.environ.get("OPENCODE_API_KEY"):
        warnings.append(
            "OPENCODE_API_KEY is not set: the opencode-go provider will refuse model requests. "
            "Export it in the environment the worker runs from (never in config files)."
        )
    payload = {
        "ok": not errors,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "config": config.public(),
    }
    _print(payload, args.json)
    return 0 if payload["ok"] else 1


def cmd_install_opencode(args) -> int:
    _config(args)  # validate before generating anything
    template_path = ROOT / "config" / "opencode.template.json"
    if not template_path.is_file():
        print(f"template missing: {template_path}", file=sys.stderr)
        return 2
    target = ROOT / "opencode.json"
    if target.exists() and not args.force:
        print(f"{target} already exists; pass --force to regenerate", file=sys.stderr)
        return 2
    browse_cli = os.environ.get("JOBSCAN_BROWSE_CLI") or "/home/kavin/browse/cli/dist/cli.mjs"
    body = template_path.read_text(encoding="utf-8")
    body = body.replace("{{PYTHON}}", sys.executable)
    config_file = Path(getattr(args, "config", "") or (ROOT / "config" / "agent.json")).expanduser()
    if not config_file.is_absolute():
        config_file = (ROOT / config_file).resolve()
    body = body.replace("{{CONFIG}}", str(config_file))
    body = body.replace("{{BROWSE_CLI}}", browse_cli)
    body = body.replace("{{NODE}}", shutil.which("node") or "node")
    target.write_text(body + "\n", encoding="utf-8")
    print(f"wrote {target}")
    if not Path(browse_cli).is_file():
        print(
            "warning: browse CLI not found; edit opencode.json or install browse with "
            "`node /path/to/browse/cli/dist/cli.mjs install --opencode $(which opencode)`",
            file=sys.stderr,
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobscan-agent", description=__doc__)
    parser.add_argument("--config", default="", help="path to config/agent.json")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create the task ledger")
    init.add_argument("--json", action="store_true")
    init.set_defaults(func=cmd_init)

    tick = sub.add_parser("tick", help="recover, budget, claim and spawn workers")
    tick.add_argument("--max-tasks", type=int, default=None)
    tick.add_argument("--no-spawn", action="store_true", help="run the task inline")
    tick.add_argument("--dry-run", action="store_true", help="write prompts but do not call opencode")
    tick.add_argument("--json", action="store_true")
    tick.set_defaults(func=cmd_tick)

    status = sub.add_parser("status", help="show queue, budget and recent tasks")
    status.add_argument("--limit", type=int, default=20)
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=cmd_status)

    tasks = sub.add_parser("tasks", help="list tasks")
    tasks.add_argument("--status", default="")
    tasks.add_argument("--kind", default="")
    tasks.add_argument("--limit", type=int, default=50)
    tasks.add_argument("--json", action="store_true")
    tasks.set_defaults(func=cmd_tasks)

    show = sub.add_parser("show", help="show one task, its runs and events")
    show.add_argument("id", type=int)
    show.add_argument("--limit", type=int, default=100)
    show.set_defaults(func=cmd_show)

    cancel = sub.add_parser("cancel", help="cancel a queued or active task")
    cancel.add_argument("id", type=int)
    cancel.add_argument("--reason", default="cancelled by operator")
    cancel.set_defaults(func=cmd_cancel)

    search = sub.add_parser("enqueue-search", help="queue a lead-resolution or discovery task")
    search.add_argument("--limit", type=int, default=12)
    search.add_argument("--lead-key", action="append", default=[])
    search.add_argument(
        "--discover",
        action="store_true",
        help="queue a browser-led discovery task; runs even with no pending leads",
    )
    search.set_defaults(func=cmd_enqueue_search)

    apply_cmd = sub.add_parser("enqueue-apply", help="queue application-preparation tasks")
    apply_cmd.add_argument("--limit", type=int, default=None)
    apply_cmd.add_argument("--id", type=int, default=0)
    apply_cmd.add_argument(
        "--step",
        type=int,
        default=0,
        help="portal step to plan (0 = the whole form); steps > 0 use their own dedupe key",
    )
    apply_cmd.set_defaults(func=cmd_enqueue_apply)

    approve = sub.add_parser(
        "approve-plan",
        help="execute a reviewed plan: fill preview (screenshots, no filing) by default",
    )
    approve.add_argument("id", type=int)
    approve.add_argument(
        "--plan",
        default="",
        help="path to the reviewed plan (default: the newest ledger plan for this application)",
    )
    approve.add_argument(
        "--submit",
        action="store_true",
        help="append the deterministic submit click and file through the claim/authorization/receipt gates",
    )
    approve.add_argument("--json", action="store_true")
    approve.set_defaults(func=cmd_approve_plan)

    receipt = sub.add_parser(
        "verify-receipt",
        help="record a crashed submission as submitted from its stored, re-validated evidence",
    )
    receipt.add_argument("id", type=int)
    receipt.add_argument("--evidence", required=True, help="path to confirmation.json from the crashed run")
    receipt.set_defaults(func=cmd_verify_receipt)

    doctor = sub.add_parser("doctor", help="check binaries, DBs, prompts and policy")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=cmd_doctor)

    install = sub.add_parser("install-opencode", help="generate opencode.json with MCP servers and agents")
    install.add_argument("--force", action="store_true")
    install.set_defaults(func=cmd_install_opencode)

    mcp = sub.add_parser("mcp", help="run the MCP stdio server")
    mcp.set_defaults(func=lambda args: __import__("jobscan.agent.mcp", fromlist=["main"]).main())
    return parser


def main(argv: list[str] | None = None) -> int:
    # The repo's .env (if present) seeds the environment before any command
    # runs; exported variables always win over the file.
    apply_env_file()
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "limit", None) is None and args.command == "enqueue-apply":
        try:
            args.limit = _config(args).apply.max_per_day
        except ConfigError:
            args.limit = 1
    try:
        return int(args.func(args))
    except ConfigError as error:
        print(f"config: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
