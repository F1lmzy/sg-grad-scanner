from __future__ import annotations

import concurrent.futures as cf
import fcntl
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .adapters import ADAPTERS
from .config import ConfigError, SourceSpec, enabled_specs, load_config
from .discovery import _is_agency
from .db import (
    auto_board_specs, connect, eligible_open_count, finish_run, get_board,
    init_schema, mark_leads_deduped, mark_missing, new_postings, open_count,
    record_board_result, record_source, source_results, start_run,
    unresolved_leads, upsert_board, upsert_jobs,
)
from .http import HttpClient
from .models import FetchResult
from .notify import emit_alerts
from .report import write_reports


@dataclass
class RunOptions:
    config_path: str
    db_path: str
    report_dir: str
    companies: tuple[str, ...] = ()
    adapters: tuple[str, ...] = ()
    board_keys: tuple[tuple[str, str], ...] = ()
    tiers: tuple[str, ...] = ()
    limit: int = 0
    max_workers: int = 8
    timeout: float = 30.0
    retries: int = 2
    fail_on_degraded: bool = True
    quiet: bool = False
    close_after: int = 2
    subset: bool = False
    include_auto: bool = True
    due_only: bool = False
    alert: bool = False
    include_likely: bool = False
    max_alerts: int = 20
    alert_baseline: bool = False
    alert_to_stderr: bool = False


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _select(specs: list[SourceSpec], options: RunOptions) -> list[SourceSpec]:
    chosen = [s for s in specs if s.enabled]
    if options.adapters:
        wanted = {a.lower() for a in options.adapters}
        chosen = [s for s in chosen if s.adapter in wanted]
    if options.companies:
        wanted = {c.casefold().strip() for c in options.companies}
        chosen = [s for s in chosen if s.company.casefold().strip() in wanted]
    if options.board_keys:
        wanted = {(str(a), str(b)) for a, b in options.board_keys}
        chosen = [s for s in chosen if s.key in wanted]
    if options.tiers:
        wanted = {t.lower() for t in options.tiers}
        if "all" not in wanted:
            chosen = [s for s in chosen if s.tier in wanted]
    if options.limit:
        chosen = chosen[: options.limit]
    return chosen


def _auto_specs(conn) -> list[SourceSpec]:
    specs = []
    for row in auto_board_specs(conn):
        try:
            params = json.loads(row.get("params_json") or "{}")
        except (TypeError, ValueError):
            params = {}
        specs.append(SourceSpec(
            company=row["company"],
            adapter=row["source"],
            board=row["board"],
            enabled=True,
            required=False,
            careers_url=row.get("careers_url") or "",
            tier=row.get("tier") or "warm",
            poll_interval_minutes=int(row.get("poll_interval_minutes") or 120),
            params=params if isinstance(params, dict) else {},
            notes=f"auto-discovered from {row.get('discovered_from') or 'discovery'}",
        ))
    return specs


def _merge_specs(configured: list[SourceSpec], auto: list[SourceSpec]) -> list[SourceSpec]:
    seen = {spec.key for spec in configured}
    merged = list(configured)
    for spec in auto:
        if spec.key not in seen:
            merged.append(spec)
            seen.add(spec.key)
    return merged


def _due_specs(conn, specs: list[SourceSpec], now: datetime) -> list[SourceSpec]:
    due = []
    for spec in specs:
        board = get_board(conn, spec.adapter, spec.board)
        if not board or not board["last_attempt_at"]:
            due.append(spec)
            continue
        try:
            last = datetime.fromisoformat(str(board["last_attempt_at"]).replace("Z", "+00:00"))
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            due.append(spec)
            continue
        age_minutes = (now - last).total_seconds() / 60
        if age_minutes >= max(1, int(spec.poll_interval_minutes or 120)):
            due.append(spec)
    return due


def _fetch_one(spec: SourceSpec, known: dict[str, bool], options: RunOptions) -> tuple[SourceSpec, FetchResult]:
    started = time.monotonic()
    fn = ADAPTERS.get(spec.adapter)
    if fn is None:
        result = FetchResult(
            source=spec.adapter, board=spec.board, company=spec.company,
            error=f"unknown adapter: {spec.adapter}",
        )
        return spec, result
    is_sf = spec.adapter == "successfactors"
    client = HttpClient(
        timeout=float(spec.param("timeout", 45 if is_sf else options.timeout)),
        retries=int(spec.param("retries", 4 if is_sf else options.retries)),
        backoff=float(spec.param("backoff", 1.5 if is_sf else 0.8)),
        retry_forbidden=bool(spec.param("retry_forbidden", spec.adapter == "eightfold")),
    )
    try:
        response = fn(spec, client, known)
    except Exception as exc:  # noqa: BLE001 - one adapter must not kill the run
        response = FetchResult(
            source=spec.adapter, board=spec.board, company=spec.company,
            error=f"{type(exc).__name__}: {exc}",
        )
    response.duration_ms = int((time.monotonic() - started) * 1000)
    return spec, response


def _lag_stats(rows: Iterable) -> dict[str, int | None]:
    values = sorted(
        int(row["detected_lag_minutes"]) for row in rows
        if row["detected_lag_minutes"] is not None
    )
    if not values:
        return {"median": None, "p90": None, "count": 0}
    median = values[len(values) // 2]
    p90 = values[min(len(values) - 1, int(len(values) * 0.9))]
    return {"median": median, "p90": p90, "count": len(values)}


def run_once(options: RunOptions) -> tuple[int, str, dict]:
    """Run one scan. Returns (exit_code, markdown, payload)."""
    try:
        configured = load_config(options.config_path)
    except ConfigError as exc:
        message = f"## Scan aborted\n\n{exc}\n"
        return 3, message, {"error": str(exc)}

    Path(options.db_path).parent.mkdir(parents=True, exist_ok=True)
    lock_path = Path(options.db_path).parent / "scan.lock"
    lock_handle = open(lock_path, "a+")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_handle.close()
        message = "## Scan skipped\n\nAnother scan holds the lock.\n"
        return 4, message, {"error": "locked"}

    try:
        conn = connect(options.db_path)
        init_schema(conn)

        auto = _auto_specs(conn) if options.include_auto else []
        specs = _merge_specs(configured, auto)
        specs = _select(specs, options)
        if not specs:
            message = "## Scan aborted\n\nNo enabled sources matched the selection.\n"
            conn.close()
            return 3, message, {"error": "no sources"}

        configured_keys = {spec.key for spec in configured}
        auto_keys = {spec.key for spec in auto} - configured_keys
        now_dt = datetime.now(timezone.utc)
        for spec in specs:
            upsert_board(
                conn,
                source=spec.adapter,
                board=spec.board,
                company=spec.company,
                now=_utc_now(),
                enabled=spec.enabled,
                required=spec.required,
                auto=spec.key in auto_keys,
                tier=spec.tier,
                poll_interval_minutes=spec.poll_interval_minutes,
                careers_url=spec.careers_url,
                discovered_from="config" if spec.key in configured_keys else spec.notes,
                params=spec.params,
            )
        if options.due_only:
            specs = _due_specs(conn, specs, now_dt)
            if not specs:
                conn.close()
                message = "## Scan skipped\n\nNo boards are due.\n"
                return 0, message, {
                    "run": {},
                    "counts": {"new": 0, "eligible": 0, "likely": 0, "review": 0},
                }

        run_id = _run_id()
        started_at = _utc_now()
        start_run(conn, run_id, started_at, len(specs))

        known: dict[tuple[str, str], dict[str, bool]] = {}
        for spec in specs:
            known[spec.key] = {
                row[0]: bool(row[1]) for row in conn.execute(
                    "SELECT key, description FROM postings WHERE source=? AND board=?",
                    (spec.adapter, spec.board),
                )
            }
        boards_before = {spec.key: get_board(conn, spec.adapter, spec.board) for spec in specs}

        results: list[tuple[SourceSpec, FetchResult]] = []
        with cf.ThreadPoolExecutor(max_workers=max(1, options.max_workers)) as pool:
            futures = {
                pool.submit(_fetch_one, spec, known[spec.key], options): spec
                for spec in specs
            }
            for future in cf.as_completed(futures):
                results.append(future.result())

        sources_ok = sources_partial = sources_failed = 0
        required_total = required_ok = required_partial = required_failed = 0
        postings_seen = 0
        new_keys: list[str] = []
        closed_total = 0

        for spec, response in results:
            board = boards_before.get(spec.key)
            baseline = bool(response.ok and (board is None or not board["first_ok_at"]))
            record_source(conn, run_id, response, baseline=baseline)
            if response.jobs:
                keys, _ = upsert_jobs(
                    conn, response.jobs, run_id, _utc_now(),
                    alertable=not baseline or options.alert_baseline,
                )
                new_keys.extend(keys)
            postings_seen += len(response.jobs)
            record_board_result(conn, spec, response, _utc_now())

            if response.ok:
                sources_ok += 1
                closed_total += mark_missing(
                    conn, spec.adapter, spec.board, started_at, _utc_now(),
                    close_after=int(spec.param(
                        "close_after",
                        5 if spec.adapter == "custom_html" else options.close_after,
                    )),
                )
            elif response.error:
                sources_failed += 1
            else:
                sources_partial += 1

            if spec.required:
                required_total += 1
                if response.ok:
                    required_ok += 1
                elif response.error:
                    required_failed += 1
                else:
                    required_partial += 1

        mark_leads_deduped(conn)
        coverage = (required_ok / required_total * 100.0) if required_total else 100.0
        status = "ok" if required_failed == 0 and required_partial == 0 else "degraded"
        finished_at = _utc_now()
        finish_run(
            conn, run_id,
            finished_at=finished_at,
            status=status,
            sources_total=len(specs),
            sources_ok=sources_ok,
            sources_partial=sources_partial,
            sources_failed=sources_failed,
            postings_seen=postings_seen,
            new_postings=len(new_keys),
            closed_postings=closed_total,
            coverage_pct=coverage,
            error="" if status == "ok" else (
                f"{required_failed} required source(s) failed, "
                f"{required_partial} partial"
            ),
        )

        run_row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        run = dict(run_row) if run_row else {
            "id": run_id, "started_at": started_at, "finished_at": finished_at,
            "status": status, "closed_postings": closed_total,
        }
        new_rows = new_postings(conn, run_id)
        leads = [
            dict(row) for row in unresolved_leads(conn, limit=50)
            if not _is_agency(row["company"])
        ]
        source_rows = []
        for row in source_results(conn, run_id):
            item = dict(row)
            spec = next(
                (s for s in specs if s.adapter == item["source"] and s.board == item["board"]),
                None,
            )
            item["_required"] = spec.required if spec else True
            item["_tier"] = spec.tier if spec else "warm"
            item["_auto"] = bool(spec and spec.key in auto_keys)
            source_rows.append(item)
        open_total = open_count(conn)
        eligible_total = eligible_open_count(conn)

        confirmed = sum(1 for r in new_rows if r["eligible"])
        likely = sum(
            1 for r in new_rows
            if not r["eligible"] and str(r["entry_confidence"] or "").startswith("likely")
        )
        review = sum(
            1 for r in new_rows
            if not r["eligible"] and r["singapore"] and r["full_time"]
            and r["target_domain"] and r["eligibility_reason"] == "entry_band_unconfirmed"
        )
        baseline_count = sum(1 for r in new_rows if not r["alertable"])
        lag = _lag_stats(new_rows)

        alerts = {"sent": 0, "skipped": 0, "failed": 0}
        if options.alert:
            alerts = emit_alerts(
                conn, run, new_rows, leads,
                alert=True,
                include_likely=options.include_likely,
                max_alerts=options.max_alerts,
                stream=sys.stderr if options.alert_to_stderr else sys.stdout,
                outbox_path=str(Path(options.report_dir) / "alerts.jsonl"),
            )

        conn.close()

        markdown, json_path = write_reports(
            options.report_dir, run, new_rows, source_rows,
            open_count=open_total, eligible_open=eligible_total,
            leads=leads, latest=not options.subset,
        )
        payload = {
            "run": run,
            "json_report": json_path,
            "counts": {
                "new": len(new_rows),
                "eligible": confirmed,
                "confirmed": confirmed,
                "likely": likely,
                "review": review,
                "baseline": baseline_count,
                "closed": closed_total,
                "open": open_total,
                "eligible_open": eligible_total,
                "leads_unresolved": len(leads),
            },
            "detection_lag_minutes": lag,
            "alerts": alerts,
        }
        code = 0 if (status == "ok" or not options.fail_on_degraded) else 2
        return code, markdown, payload
    finally:
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_UN)
        finally:
            lock_handle.close()
