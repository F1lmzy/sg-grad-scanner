#!/usr/bin/env python3
"""Deterministic SG job scanner.

Usage:
    python3 scan.py run [--company NAME] [--adapter workday] [--limit N]
    python3 scan.py discover --query 'site:*.myworkdayjobs.com "Software Engineer" "Singapore"'
    python3 scan.py discover --apply
    python3 scan.py list --new
    python3 scan.py validate-config
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = str(ROOT / "config" / "companies.json")
DEFAULT_DB = str(ROOT / "data" / "jobscan.sqlite3")
DEFAULT_REPORTS = str(ROOT / "reports")
DEFAULT_APPLY_DB = str(ROOT / "data" / "applications.sqlite3")


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--db", default=DEFAULT_DB)


def cmd_run(args) -> int:
    from jobscan.run import RunOptions, run_once

    options = RunOptions(
        config_path=args.config,
        db_path=args.db,
        report_dir=args.report_dir,
        companies=tuple(args.company or ()),
        adapters=tuple(args.adapter or ()),
        board_keys=tuple(
            tuple(part.split(":", 1)) for part in (args.board or []) if ":" in part
        ),
        tiers=tuple(args.tier or ()),
        limit=args.limit,
        max_workers=args.max_workers,
        timeout=args.timeout,
        retries=args.retries,
        fail_on_degraded=not args.no_fail,
        quiet=args.quiet,
        subset=bool(
            args.company or args.adapter or args.board or args.tier or args.limit
            or args.due_only
        ),
        include_auto=not args.no_auto,
        due_only=args.due_only,
        alert=args.alert,
        include_likely=args.include_likely,
        max_alerts=args.max_alerts,
        alert_baseline=args.alert_baseline,
        alert_to_stderr=bool(args.json),
    )
    code, markdown, payload = run_once(options)
    if args.json:
        print(json.dumps(payload, indent=1, ensure_ascii=False))
    elif not args.quiet:
        counts = payload.get("counts", {})
        clean_zero = (
            args.quiet_empty
            and "error" not in payload
            and payload.get("run", {}).get("status") in {"ok", None}
            and counts.get("new", 0) == 0
            and counts.get("eligible", 0) == 0
            and counts.get("review", 0) == 0
            and counts.get("likely", 0) == 0
        )
        if not clean_zero:
            sys.stdout.write(markdown)
    return code


def cmd_discover(args) -> int:
    from jobscan.discovery import discover, render_discovery

    report = discover(
        db_path=args.db,
        config_path=args.config,
        titles=args.title or None,
        location=args.location,
        hosts=args.host or None,
        query=args.query or "",
        channels=args.channel or None,
        limit=args.limit,
        pages=args.pages,
        delay=args.delay,
        max_candidates=args.max_candidates,
        max_queries=args.max_queries,
        apply=args.apply,
        posted_within_days=args.posted_within_days,
        max_leads=args.max_leads,
        max_sources=args.max_sources,
        scan=args.scan,
        write_config=args.write_config,
        from_seed=args.from_seed,
        careers_url=args.careers_url,
        max_seed=args.max_seed,
        report_dir=args.report_dir,
    )
    if args.json:
        print(json.dumps(report, indent=1, ensure_ascii=False))
    else:
        sys.stdout.write(render_discovery(report))
    # A run where every search channel failed is not "no new boards".
    if (
        report["candidates"] == 0
        and sum(report["channel_counts"].values()) == 0
        and report["search_errors"]
    ):
        return 2
    return 0


def _connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def cmd_list(args) -> int:
    from jobscan.db import init_schema

    conn = _connect(args.db)
    init_schema(conn)
    where = []
    params: list = []
    if args.new:
        run = conn.execute(
            "SELECT id FROM runs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        if not run:
            print("no runs yet")
            return 0
        where.append("first_seen_run=?")
        params.append(run["id"])
    if args.open:
        where.append("closed_at IS NULL")
    if args.eligible:
        where.append("eligible=1")
    if args.confidence:
        where.append("entry_confidence LIKE ?")
        params.append(f"{args.confidence}%")
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    rows = conn.execute(
        f"SELECT * FROM postings{clause} ORDER BY eligible DESC, company, title LIMIT ?",
        (*params, args.limit),
    ).fetchall()
    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=1, ensure_ascii=False))
        return 0
    for row in rows:
        print(
            f"{'NEW' if args.new else 'OPEN':4} "
            f"{'ELIG' if row['eligible'] else 'HOLD'} "
            f"{row['company']} | {row['title']} | {row['location']} | "
            f"{row['url']} | {row['entry_confidence'] or '-'} | {row['eligibility_reason']}"
        )
    print(f"-- {len(rows)} rows")
    return 0


def cmd_report(args) -> int:
    path = Path(args.report_dir) / "latest.md"
    if args.run:
        path = Path(args.report_dir) / "runs" / f"{args.run}.json"
        if not path.exists():
            print(f"no report: {path}", file=sys.stderr)
            return 1
        print(path.read_text(encoding="utf-8"))
        return 0
    if not path.exists():
        print(f"no report: {path}", file=sys.stderr)
        return 1
    sys.stdout.write(path.read_text(encoding="utf-8"))
    return 0


def cmd_validate(args) -> int:
    from jobscan.config import load_config

    specs = load_config(args.config)
    enabled = [s for s in specs if s.enabled]
    required = [s for s in enabled if s.required]
    print(f"config: {args.config}")
    print(f"sources: {len(specs)} total, {len(enabled)} enabled, {len(required)} required")
    by_adapter: dict[str, int] = {}
    for spec in enabled:
        by_adapter[spec.adapter] = by_adapter.get(spec.adapter, 0) + 1
    for adapter, count in sorted(by_adapter.items()):
        print(f"  {adapter:16} {count}")
    tiers: dict[str, int] = {}
    for spec in enabled:
        tiers[spec.tier] = tiers.get(spec.tier, 0) + 1
    print("tiers: " + ", ".join(f"{k}={v}" for k, v in sorted(tiers.items())))
    disabled = [s for s in specs if not s.enabled]
    if disabled:
        print(f"disabled: {len(disabled)}")
        for spec in disabled[:10]:
            print(f"  {spec.company}: {spec.notes}")
    return 0


def cmd_init(args) -> int:
    from jobscan.db import connect, init_schema

    conn = connect(args.db)
    init_schema(conn)
    conn.close()
    print(f"initialised {args.db}")
    return 0


def cmd_boards(args) -> int:
    from jobscan.db import connect, init_schema

    conn = connect(args.db)
    init_schema(conn)
    where = " WHERE auto=1" if args.auto else ""
    rows = conn.execute(
        f"SELECT * FROM boards{where} ORDER BY tier, company, source, board"
    ).fetchall()
    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=1, ensure_ascii=False))
        return 0
    for row in rows:
        health = "OK" if row["last_ok_at"] else ("ERR" if row["last_error"] else "NEW")
        print(
            f"{health:3} {'on ' if row['enabled'] else 'off'} {row['tier']:4} "
            f"{'auto' if row['auto'] else 'cfg ':4} "
            f"{row['source']:15} {row['company'][:28]:28} "
            f"jobs={row['last_job_count']:5} sg={row['last_sg_count']:4} "
            f"eligible={row['last_eligible_count']:3} "
            f"last_ok={row['last_ok_at'] or '-'} "
            f"{row['last_error'][:80]}"
        )
    print(f"-- {len(rows)} boards")
    return 0


def cmd_status(args) -> int:
    from jobscan.db import connect, init_schema

    conn = connect(args.db)
    init_schema(conn)
    run = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT 1").fetchone()
    if not run:
        print("no runs yet")
        return 0
    print(json.dumps(dict(run), indent=1, ensure_ascii=False))
    boards = conn.execute(
        "SELECT COUNT(*) n, SUM(CASE WHEN last_ok_at IS NOT NULL THEN 1 ELSE 0 END) ok, "
        "SUM(CASE WHEN consecutive_failures >= 3 THEN 1 ELSE 0 END) dead FROM boards"
    ).fetchone()
    print(json.dumps(dict(boards), indent=1))
    return 0


def cmd_audit(args) -> int:
    from jobscan.db import connect, init_schema

    conn = connect(args.db)
    init_schema(conn)
    rows = conn.execute(
        """
        SELECT source, board, company, COUNT(*) n,
               SUM(CASE WHEN location='' THEN 1 ELSE 0 END) empty,
               SUM(CASE WHEN singapore=1 THEN 1 ELSE 0 END) sg,
               SUM(CASE WHEN eligible=1 THEN 1 ELSE 0 END) eligible
        FROM postings WHERE closed_at IS NULL
        GROUP BY source, board, company
        HAVING empty > 0
        ORDER BY empty DESC, n DESC
        """
    ).fetchall()
    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=1, ensure_ascii=False))
        return 0
    for row in rows:
        print(
            f"{row['source']:15} {row['company'][:30]:30} {row['board'][:48]:48} "
            f"n={row['n']:5} empty={row['empty']:5} sg={row['sg']:4} eligible={row['eligible']:3}"
        )
    print(f"-- {len(rows)} boards with empty locations")
    return 0


def cmd_reevaluate(args) -> int:
    from jobscan.db import connect, init_schema
    from jobscan.eligibility import evaluate
    from jobscan.models import Job

    conn = connect(args.db)
    init_schema(conn)
    rows = conn.execute("SELECT * FROM postings").fetchall()
    changed = 0
    for row in rows:
        job = Job(
            source=row["source"], board=row["board"], external_id=row["external_id"],
            company=row["company"], title=row["title"], location=row["location"],
            url=row["url"], description=row["description"],
            posted_at=row["posted_at"], employment_type=row["employment_type"],
        )
        verdict = evaluate(job)
        conn.execute(
            """
            UPDATE postings SET eligible=?, eligibility_reason=?, singapore=?,
                full_time=?, entry_band=?, target_domain=?, entry_confidence=?,
                entry_evidence_quote=?, entry_evidence_hash=?,
                experience_min_years=?, experience_max_years=?
            WHERE key=?
            """,
            (
                1 if verdict.eligible else 0, verdict.reason,
                1 if verdict.singapore else 0, 1 if verdict.full_time else 0,
                1 if verdict.entry_band else 0, 1 if verdict.target_domain else 0,
                verdict.confidence, verdict.evidence_quote, verdict.evidence_hash,
                verdict.experience_min_years, verdict.experience_max_years,
                row["key"],
            ),
        )
        changed += 1
    conn.commit()
    print(f"reevaluated {changed} postings")
    return 0


def cmd_apply(args) -> int:
    from jobscan.apply.cli import dispatch

    return dispatch(args)


def cmd_agent(args) -> int:
    from jobscan.agent.cli import main as agent_main

    return agent_main(list(args.agent_args or []))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="deterministic Singapore job scanner")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="scan all enabled boards and report new roles")
    _common(run)
    run.add_argument("--report-dir", default=DEFAULT_REPORTS)
    run.add_argument("--company", action="append", default=[])
    run.add_argument("--adapter", action="append", default=[])
    run.add_argument("--board", action="append", default=[],
                     help="only these source:board keys (repeatable)")
    run.add_argument("--tier", action="append", default=[],
                     help="hot, warm, cold, or all (repeatable)")
    run.add_argument("--due-only", action="store_true",
                     help="only boards whose poll interval has elapsed")
    run.add_argument("--no-auto", action="store_true",
                     help="exclude auto-discovered boards")
    run.add_argument("--alert", action="store_true",
                     help="emit a deduplicated alert for new confirmed roles")
    run.add_argument("--include-likely", action="store_true",
                     help="include likely entry-level roles in alerts")
    run.add_argument("--max-alerts", type=int, default=20)
    run.add_argument("--alert-baseline", action="store_true",
                     help="alert on the first scan of a newly registered board")
    run.add_argument("--limit", type=int, default=0)
    run.add_argument("--max-workers", type=int, default=8)
    run.add_argument("--timeout", type=float, default=30.0)
    run.add_argument("--retries", type=int, default=2)
    run.add_argument("--no-fail", action="store_true",
                     help="exit 0 even when a required source is degraded")
    run.add_argument("--quiet", action="store_true")
    run.add_argument("--quiet-empty", action="store_true",
                     help="print nothing when a clean run found no target roles")
    run.add_argument("--json", action="store_true")

    discover = sub.add_parser("discover", help="find new ATS boards and entry-level leads")
    _common(discover)
    discover.add_argument("--query", default="")
    discover.add_argument("--title", action="append", default=[])
    discover.add_argument("--location", default="Singapore")
    discover.add_argument("--host", action="append", default=[])
    discover.add_argument("--channel", action="append", default=[])
    discover.add_argument("--limit", type=int, default=10)
    discover.add_argument("--pages", type=int, default=1)
    discover.add_argument("--delay", type=float, default=1.2)
    discover.add_argument("--max-candidates", type=int, default=200)
    discover.add_argument("--max-queries", type=int, default=30,
                          help="stop after N queries (0 = all; default 30)")
    discover.add_argument("--apply", action="store_true",
                          help="register validated boards in the DB (auto=1)")
    discover.add_argument("--write-config", action="store_true",
                          help="also append validated boards to config/companies.json")
    discover.add_argument("--scan", action="store_true",
                          help="immediately scan newly registered boards")
    discover.add_argument("--posted-within-days", type=int, default=1)
    discover.add_argument("--max-leads", type=int, default=200)
    discover.add_argument("--max-sources", type=int, default=11)
    discover.add_argument("--from-seed", action="store_true",
                          help="probe the seed company list for ATS boards")
    discover.add_argument("--max-seed", type=int, default=20)
    discover.add_argument("--careers-url", default="",
                          help="fingerprint this careers page for an ATS board")
    discover.add_argument("--report-dir", default=DEFAULT_REPORTS)
    discover.add_argument("--json", action="store_true")

    apply_cmd = sub.add_parser("apply", help="auto-apply subsystem (intake, review, evidence)")
    apply_sub = apply_cmd.add_subparsers(dest="apply_command", required=True)

    def _apply_common(command):
        command.add_argument("--db", default=DEFAULT_DB)
        command.add_argument("--apply-db", default=DEFAULT_APPLY_DB)
        command.add_argument("--apply-config", default=str(ROOT / "config" / "apply.json"))
        command.add_argument("--profile", default="")
        command.add_argument("--policy", default="")
        command.add_argument("--json", action="store_true")

    doctor = apply_sub.add_parser("doctor", help="check profile, engine, DB and config")
    _apply_common(doctor)
    doctor.add_argument("--deep", action="store_true", help="also probe optional integrations")

    validate_profile = apply_sub.add_parser("validate-profile", help="validate the candidate profile")
    _apply_common(validate_profile)

    migrate = apply_sub.add_parser("migrate", help="copy the legacy queue into the apply DB")
    _apply_common(migrate)
    migrate.add_argument("--from", dest="source", default=str(ROOT / "application_queue.sqlite3"))
    migrate.add_argument("--force", action="store_true")

    enqueue = apply_sub.add_parser("enqueue", help="rank eligible postings into the application queue")
    _apply_common(enqueue)
    enqueue.add_argument("--limit", type=int, default=20)
    enqueue.add_argument("--min-score", type=float, default=None)
    enqueue.add_argument("--max-age-days", type=int, default=None)
    enqueue.add_argument("--mode", default="", choices=["", "auto", "review", "dry_run"])
    enqueue.add_argument("--dry-run", action="store_true")

    listing_apply = apply_sub.add_parser("list", help="list queued applications")
    _apply_common(listing_apply)
    listing_apply.add_argument("--status", default="")
    listing_apply.add_argument("--limit", type=int, default=30)

    show = apply_sub.add_parser("show", help="show one application, its answers and events")
    _apply_common(show)
    show.add_argument("id", type=int)

    report_apply = apply_sub.add_parser("report", help="application funnel and per-ATS report")
    _apply_common(report_apply)

    run_apply = apply_sub.add_parser("run", help="process queued applications (Phase 1)")
    _apply_common(run_apply)
    run_apply.add_argument("--once", action="store_true")
    run_apply.add_argument("--max", type=int, default=1)
    run_apply.add_argument("--mode", default="", choices=["", "auto", "review", "dry_run"])
    run_apply.add_argument("--id", type=int, default=0)
    run_apply.add_argument("--dry-run", action="store_true")
    run_apply.add_argument("--headed", action="store_true")

    listing = sub.add_parser("list", help="list postings from the database")
    _common(listing)
    listing.add_argument("--new", action="store_true")
    listing.add_argument("--open", action="store_true")
    listing.add_argument("--eligible", action="store_true")
    listing.add_argument("--confidence", default="",
                         help="filter by entry_confidence prefix, e.g. confirmed or likely")
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--json", action="store_true")

    report = sub.add_parser("report", help="print the latest report")
    report.add_argument("--report-dir", default=DEFAULT_REPORTS)
    report.add_argument("--run", default="")

    validate = sub.add_parser("validate-config", help="validate config and print coverage")
    _common(validate)

    boards = sub.add_parser("boards", help="show board health")
    _common(boards)
    boards.add_argument("--auto", action="store_true", help="only auto-discovered boards")
    boards.add_argument("--health", action="store_true", help="show health columns (default)")
    boards.add_argument("--json", action="store_true")

    status = sub.add_parser("status", help="show the latest run and board health")
    _common(status)

    reevaluate = sub.add_parser("reevaluate", help="recompute eligibility for stored postings")
    _common(reevaluate)

    audit = sub.add_parser("audit", help="find boards with missing locations")
    _common(audit)
    audit.add_argument("--json", action="store_true")

    init = sub.add_parser("init", help="initialise the database")
    init.add_argument("--db", default=DEFAULT_DB)

    agent = sub.add_parser(
        "agent",
        help="agentic control plane (ledger, opencode workers, MCP tools)",
    )
    agent.add_argument("agent_args", nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    if not args.command:
        args = parser.parse_args(["run", *sys.argv[1:]])
    handlers = {
        "run": cmd_run,
        "discover": cmd_discover,
        "apply": cmd_apply,
        "agent": cmd_agent,
        "list": cmd_list,
        "report": cmd_report,
        "validate-config": cmd_validate,
        "boards": cmd_boards,
        "status": cmd_status,
        "reevaluate": cmd_reevaluate,
        "audit": cmd_audit,
        "init": cmd_init,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
