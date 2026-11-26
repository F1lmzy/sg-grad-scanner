"""``scan.py apply`` commands.

Phase 0 wires intake, inspection, migration and doctor.  The browser worker is
intentionally not enabled here; it lands with the portal/driver phase and is
guarded by ``config/apply.json`` mode + caps.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import queue
from .intake import DEFAULT_SCAN_DB, run_intake
from .portals import default_registry
from .profile import Profile, ProfileError, load_profile
from .schema import describe, ensure_schema

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_APPLY_DB = ROOT / "data" / "applications.sqlite3"
DEFAULT_APPLY_CONFIG = ROOT / "config" / "apply.json"


def _json(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True, default=str))


def _print_table(rows: list[dict[str, Any]], columns: list[str]) -> None:
    if not rows:
        print("(none)")
        return
    widths = {column: len(column) for column in columns}
    for row in rows:
        for column in columns:
            widths[column] = max(widths[column], len(str(row.get(column) or "")))
    print("  ".join(column.ljust(widths[column]) for column in columns))
    print("  ".join("-" * widths[column] for column in columns))
    for row in rows:
        print("  ".join(str(row.get(column) or "").ljust(widths[column]) for column in columns))


def load_apply_config(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path or os.environ.get("JOBSCAN_APPLY_CONFIG") or DEFAULT_APPLY_CONFIG)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _profile(args) -> Profile:
    return load_profile(getattr(args, "profile", None), getattr(args, "policy", None))


def cmd_doctor(args) -> int:
    report: dict[str, Any] = {"ok": True, "checks": {}, "errors": [], "warnings": []}
    try:
        profile = _profile(args)
        profile_report = profile.doctor()
        report["profile"] = profile_report.as_dict()
        if not profile_report.ok:
            report["ok"] = False
            report["errors"].extend(profile_report.errors)
        report["warnings"].extend(profile_report.warnings)
    except ProfileError as error:
        report["ok"] = False
        report["errors"].append(str(error))

    apply_config = load_apply_config(getattr(args, "apply_config", None))
    report["checks"]["apply_config"] = {
        "mode": apply_config.get("mode"),
        "daily_cap": apply_config.get("daily_cap"),
        "llm_enabled": (apply_config.get("llm") or {}).get("enabled"),
    }

    engine = Path(__file__).resolve().parent / "engine"
    for name in ("jobform_dump.mjs", "jobform_fill.mjs", "package.json"):
        path = engine / name
        report["checks"][name] = path.is_file()
        if not path.is_file():
            report["ok"] = False
            report["errors"].append(f"missing engine file: {path}")
    node = shutil.which("node")
    report["checks"]["node"] = node or ""
    if not node:
        report["ok"] = False
        report["errors"].append("node is not installed")
    playwright = engine / "node_modules" / "playwright"
    report["checks"]["playwright"] = str(playwright) if playwright.exists() else ""
    if not playwright.exists():
        report["warnings"].append(
            f"vendored Playwright is not installed; run `npm ci` in {engine}"
        )

    try:
        connection = queue._connect(args.apply_db)
        try:
            report["checks"]["apply_db"] = describe(connection)
        finally:
            connection.close()
    except Exception as error:  # pragma: no cover - diagnostic path
        report["ok"] = False
        report["errors"].append(f"apply DB is unusable: {error}")

    try:
        scan = sqlite3.connect(args.db)
        try:
            report["checks"]["scan_db"] = {
                "postings": scan.execute("SELECT COUNT(*) FROM postings").fetchone()[0],
                "eligible_open": scan.execute(
                    "SELECT COUNT(*) FROM postings WHERE eligible=1 AND closed_at IS NULL"
                ).fetchone()[0],
            }
        finally:
            scan.close()
    except Exception as error:
        report["warnings"].append(f"scan DB is not available: {error}")

    if getattr(args, "json", False):
        _json(report)
    else:
        print(f"apply doctor: {'OK' if report['ok'] else 'FAILED'}")
        for key, value in report["checks"].items():
            print(f"  {key}: {value}")
        for warning in report["warnings"]:
            print(f"  warning: {warning}")
        for error in report["errors"]:
            print(f"  error: {error}")
    return 0 if report["ok"] else 1


def cmd_validate_profile(args) -> int:
    try:
        report = _profile(args).doctor()
    except ProfileError as error:
        print(f"profile: FAILED: {error}")
        return 1
    if getattr(args, "json", False):
        _json(report.as_dict())
    else:
        print(f"profile: {'OK' if report.ok else 'FAILED'}")
        for warning in report.warnings:
            print(f"  warning: {warning}")
        for error in report.errors:
            print(f"  error: {error}")
    return 0 if report.ok else 1


def cmd_enqueue(args) -> int:
    apply_config = load_apply_config(getattr(args, "apply_config", None))
    try:
        profile = _profile(args)
        profile.assert_valid()
    except ProfileError as error:
        print(f"profile is not usable: {error}", file=sys.stderr)
        return 1
    mode = args.mode or str(apply_config.get("mode") or "review")
    result = run_intake(
        profile=profile,
        scan_db=args.db,
        apply_db=args.apply_db,
        limit=args.limit,
        min_score=args.min_score if args.min_score is not None else float(apply_config.get("min_match_score", 0.55)),
        max_age_days=args.max_age_days if args.max_age_days is not None else int(apply_config.get("max_age_days", 30)),
        mode=mode,
        dry_run=args.dry_run,
        registry=default_registry(),
    )
    if getattr(args, "json", False):
        _json(result)
    else:
        if result.get("dry_run"):
            print(f"would enqueue {result.get('would_enqueue', 0)} application(s)")
            for job in result.get("jobs", [])[: args.limit or 20]:
                print(
                    f"  {job['match_score']:.3f}  {job['ats']:<18}  "
                    f"{job['company']}  |  {job['title'][:70]}"
                )
        else:
            print(
                f"enqueued {result.get('inserted', 0)}, "
                f"duplicates {result.get('duplicates', 0)}, "
                f"rejected {len(result.get('rejected', []))}, "
                f"skipped {len(result.get('skipped', []))}"
            )
            for rejected in result.get("rejected", [])[:10]:
                print(f"  rejected {rejected.get('company')}: {rejected.get('reason')}")
    return 0


def cmd_list(args) -> int:
    rows = queue.list_jobs(db_path=args.apply_db, status=args.status)
    rows = rows[: args.limit] if args.limit else rows
    compact = [
        {
            "id": row["id"],
            "status": row["status"],
            "company": row["company"],
            "title": row["title"][:55],
            "ats": row.get("ats") or "",
            "score": f"{float(row.get('match_score') or 0):.2f}",
            "error": (row.get("review_reason") or row.get("last_error") or "")[:60],
        }
        for row in rows
    ]
    if getattr(args, "json", False):
        _json(compact)
    else:
        _print_table(compact, ["id", "status", "company", "title", "ats", "score", "error"])
    return 0


def cmd_show(args) -> int:
    connection = queue._connect(args.apply_db)
    try:
        row = connection.execute("SELECT * FROM applications WHERE id=?", (int(args.id),)).fetchone()
        if row is None:
            print(f"application {args.id} not found", file=sys.stderr)
            return 1
        payload = dict(row)
        payload["events"] = [
            dict(item) for item in connection.execute(
                "SELECT * FROM application_events WHERE application_id=? ORDER BY id", (int(args.id),)
            )
        ]
        payload["answers"] = [
            dict(item) for item in connection.execute(
                "SELECT * FROM application_answers WHERE application_id=? ORDER BY id", (int(args.id),)
            )
        ]
        payload["artifacts"] = [
            dict(item) for item in connection.execute(
                "SELECT * FROM application_artifacts WHERE application_id=? ORDER BY id", (int(args.id),)
            )
        ]
    finally:
        connection.close()
    if getattr(args, "json", False):
        _json(payload)
    else:
        for key in (
            "id", "status", "company", "title", "location", "url", "apply_url",
            "ats", "strategy", "match_score", "readiness", "mode", "attempts",
            "review_reason", "last_error", "resume_path", "cover_letter_path",
            "submitted_at", "confirmation",
        ):
            print(f"{key}: {payload.get(key)}")
        if payload["answers"]:
            print("\nanswers:")
            for answer in payload["answers"]:
                print(f"  {answer['label']}: {answer['value']} [{answer['value_source']}]")
        if payload["events"]:
            print("\nevents:")
            for event in payload["events"]:
                print(f"  {event['at']} {event['phase']} {event['action'] or ''} {event['result'] or ''}")
        if payload["artifacts"]:
            print("\nartifacts:")
            for artifact in payload["artifacts"]:
                print(f"  {artifact['kind']}: {artifact['path']}")
    return 0


def cmd_report(args) -> int:
    connection = queue._connect(args.apply_db)
    try:
        statuses = {
            row["status"]: row["n"] for row in connection.execute(
                "SELECT status, COUNT(*) AS n FROM applications GROUP BY status ORDER BY n DESC"
            )
        }
        by_ats = [
            dict(row) for row in connection.execute(
                """SELECT ats, COUNT(*) AS n,
                          SUM(CASE WHEN status='submitted' THEN 1 ELSE 0 END) AS submitted
                   FROM applications GROUP BY ats ORDER BY n DESC"""
            )
        ]
        recent = [
            dict(row) for row in connection.execute(
                """SELECT id, company, title, status, submitted_at, reviewed_at
                   FROM applications ORDER BY COALESCE(submitted_at, updated_at) DESC LIMIT 15"""
            )
        ] if _has_column(connection, "applications", "reviewed_at") else [
            dict(row) for row in connection.execute(
                """SELECT id, company, title, status, submitted_at
                   FROM applications ORDER BY COALESCE(submitted_at, updated_at) DESC LIMIT 15"""
            )
        ]
        total = sum(statuses.values())
    finally:
        connection.close()
    payload = {"total": total, "statuses": statuses, "by_ats": by_ats, "recent": recent}
    if getattr(args, "json", False):
        _json(payload)
    else:
        print(f"applications: {total}")
        for status, count in statuses.items():
            print(f"  {status:<14} {count}")
        print("\nby ATS:")
        for row in by_ats:
            print(f"  {row['ats'] or 'unknown':<18} {row['n']:>4}  submitted {row['submitted']}")
        print("\nrecent:")
        for row in recent:
            print(f"  {row['id']:>4} {row['status']:<12} {row['company']} | {row['title'][:55]}")
    return 0


def _has_column(connection: sqlite3.Connection, table: str, column: str) -> bool:
    return column in {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def cmd_migrate(args) -> int:
    source = Path(args.source).expanduser()
    target = Path(args.apply_db).expanduser()
    if not source.is_file():
        print(f"legacy queue not found: {source}", file=sys.stderr)
        return 1
    if target.exists() and not args.force:
        print(
            f"apply DB already exists: {target}; pass --force to overwrite from the legacy queue",
            file=sys.stderr,
        )
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and args.force:
        backup = target.with_suffix(target.suffix + ".bak")
        shutil.copy2(target, backup)
        target.unlink()
    source_connection = sqlite3.connect(source)
    target_connection = sqlite3.connect(target)
    try:
        source_connection.backup(target_connection)
    finally:
        source_connection.close()
        target_connection.close()
    connection = queue._connect(target)
    try:
        info = describe(connection)
        rows = {
            row["status"]: row["n"] for row in connection.execute(
                "SELECT status, COUNT(*) AS n FROM applications GROUP BY status"
            )
        }
    finally:
        connection.close()
    payload = {"migrated": str(source), "to": str(target), "schema": info, "statuses": rows}
    if getattr(args, "json", False):
        _json(payload)
    else:
        print(f"migrated {source} -> {target}")
        print(f"  applications: {info['applications']}  schema: {info['version']}")
        for status, count in rows.items():
            print(f"  {status}: {count}")
    return 0


def cmd_run(args) -> int:
    """Phase 0 placeholder: the browser worker is deliberately not enabled."""
    print(
        "the apply worker is not enabled yet. Phase 0 provides intake/inspection; "
        "the portal driver and submission gate land in the next phase.",
        file=sys.stderr,
    )
    return 2


def dispatch(args) -> int:
    handlers = {
        "doctor": cmd_doctor,
        "validate-profile": cmd_validate_profile,
        "enqueue": cmd_enqueue,
        "list": cmd_list,
        "show": cmd_show,
        "report": cmd_report,
        "migrate": cmd_migrate,
        "run": cmd_run,
    }
    return handlers[args.apply_command](args)
