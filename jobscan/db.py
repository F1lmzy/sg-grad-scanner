from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .eligibility import SG_RE, evaluate
from .models import Job
from .normalize import detection_lag_minutes

SCHEMA = """
CREATE TABLE IF NOT EXISTS postings (
    key                TEXT PRIMARY KEY,
    source             TEXT NOT NULL,
    board              TEXT NOT NULL,
    external_id        TEXT NOT NULL,
    company            TEXT NOT NULL,
    title              TEXT NOT NULL,
    location           TEXT NOT NULL,
    url                TEXT NOT NULL,
    description        TEXT NOT NULL DEFAULT '',
    description_hash   TEXT NOT NULL DEFAULT '',
    posted_at          TEXT NOT NULL DEFAULT '',
    posted_at_raw      TEXT NOT NULL DEFAULT '',
    posted_at_estimated INTEGER NOT NULL DEFAULT 0,
    employment_type    TEXT NOT NULL DEFAULT '',
    remote             INTEGER NOT NULL DEFAULT 0,
    eligible           INTEGER NOT NULL DEFAULT 0,
    eligibility_reason TEXT NOT NULL DEFAULT '',
    singapore          INTEGER NOT NULL DEFAULT 0,
    full_time          INTEGER NOT NULL DEFAULT 0,
    entry_band         INTEGER NOT NULL DEFAULT 0,
    target_domain      INTEGER NOT NULL DEFAULT 0,
    entry_confidence   TEXT NOT NULL DEFAULT '',
    entry_evidence_quote TEXT NOT NULL DEFAULT '',
    entry_evidence_hash  TEXT NOT NULL DEFAULT '',
    experience_min_years REAL,
    experience_max_years REAL,
    location_source    TEXT NOT NULL DEFAULT '',
    detected_lag_minutes INTEGER,
    alertable          INTEGER NOT NULL DEFAULT 1,
    notified_at        TEXT,
    dedupe_key         TEXT NOT NULL DEFAULT '',
    duplicate_of       TEXT,
    detail_fetched_at  TEXT,
    first_seen_at      TEXT NOT NULL,
    first_seen_run     TEXT NOT NULL,
    last_seen_at       TEXT NOT NULL,
    last_verified_at   TEXT NOT NULL,
    closed_at          TEXT,
    closed_reason      TEXT,
    miss_count         INTEGER NOT NULL DEFAULT 0,
    reopen_count       INTEGER NOT NULL DEFAULT 0,
    raw_json           TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS postings_board_idx ON postings(source, board);
CREATE INDEX IF NOT EXISTS postings_open_idx ON postings(closed_at, eligible);
CREATE INDEX IF NOT EXISTS postings_first_run_idx ON postings(first_seen_run);

CREATE TABLE IF NOT EXISTS runs (
    id             TEXT PRIMARY KEY,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    status         TEXT NOT NULL,
    sources_total  INTEGER NOT NULL DEFAULT 0,
    sources_ok     INTEGER NOT NULL DEFAULT 0,
    sources_partial INTEGER NOT NULL DEFAULT 0,
    sources_failed INTEGER NOT NULL DEFAULT 0,
    postings_seen  INTEGER NOT NULL DEFAULT 0,
    new_postings   INTEGER NOT NULL DEFAULT 0,
    closed_postings INTEGER NOT NULL DEFAULT 0,
    coverage_pct   REAL NOT NULL DEFAULT 0,
    error          TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS source_runs (
    run_id      TEXT NOT NULL,
    source      TEXT NOT NULL,
    board       TEXT NOT NULL,
    company     TEXT NOT NULL,
    status      TEXT NOT NULL,
    jobs        INTEGER NOT NULL DEFAULT 0,
    total       INTEGER,
    pages       INTEGER NOT NULL DEFAULT 0,
    exhausted   INTEGER NOT NULL DEFAULT 0,
    baseline    INTEGER NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, source, board)
);

CREATE TABLE IF NOT EXISTS discovered_boards (
    adapter       TEXT NOT NULL,
    board         TEXT NOT NULL,
    company       TEXT NOT NULL,
    careers_url   TEXT NOT NULL DEFAULT '',
    source_url    TEXT NOT NULL DEFAULT '',
    query         TEXT NOT NULL DEFAULT '',
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    validated     INTEGER NOT NULL DEFAULT 0,
    job_count     INTEGER NOT NULL DEFAULT 0,
    status        TEXT NOT NULL DEFAULT 'candidate',
    PRIMARY KEY (adapter, board)
);

CREATE TABLE IF NOT EXISTS boards (
    source                 TEXT NOT NULL,
    board                  TEXT NOT NULL,
    company                TEXT NOT NULL,
    enabled                INTEGER NOT NULL DEFAULT 1,
    required               INTEGER NOT NULL DEFAULT 0,
    auto                   INTEGER NOT NULL DEFAULT 0,
    tier                   TEXT NOT NULL DEFAULT 'warm',
    poll_interval_minutes  INTEGER NOT NULL DEFAULT 120,
    careers_url            TEXT NOT NULL DEFAULT '',
    discovered_from        TEXT NOT NULL DEFAULT '',
    params_json            TEXT NOT NULL DEFAULT '{}',
    first_seen_at          TEXT NOT NULL DEFAULT '',
    first_ok_at            TEXT,
    last_attempt_at        TEXT,
    last_ok_at             TEXT,
    last_error             TEXT NOT NULL DEFAULT '',
    last_job_count         INTEGER NOT NULL DEFAULT 0,
    last_sg_count          INTEGER NOT NULL DEFAULT 0,
    last_eligible_count    INTEGER NOT NULL DEFAULT 0,
    consecutive_failures   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source, board)
);
CREATE INDEX IF NOT EXISTS boards_tier_idx ON boards(tier, last_ok_at);

CREATE TABLE IF NOT EXISTS leads (
    lead_key      TEXT PRIMARY KEY,
    channel       TEXT NOT NULL,
    company       TEXT NOT NULL,
    title         TEXT NOT NULL,
    location      TEXT NOT NULL DEFAULT '',
    url           TEXT NOT NULL DEFAULT '',
    posted_at     TEXT NOT NULL DEFAULT '',
    ats_source    TEXT NOT NULL DEFAULT '',
    board_source  TEXT NOT NULL DEFAULT '',
    board         TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'new',
    confidence    TEXT NOT NULL DEFAULT '',
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    notified_at   TEXT,
    raw_json      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS leads_status_idx ON leads(status, first_seen_at);

CREATE TABLE IF NOT EXISTS alerts (
    alert_key   TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL,
    posting_key TEXT,
    lead_key    TEXT,
    channel     TEXT NOT NULL,
    sent_at     TEXT NOT NULL,
    payload     TEXT NOT NULL DEFAULT ''
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


COLUMN_MIGRATIONS: dict[str, dict[str, str]] = {
    "postings": {
        "posted_at_raw": "TEXT NOT NULL DEFAULT ''",
        "posted_at_estimated": "INTEGER NOT NULL DEFAULT 0",
        "entry_confidence": "TEXT NOT NULL DEFAULT ''",
        "entry_evidence_quote": "TEXT NOT NULL DEFAULT ''",
        "entry_evidence_hash": "TEXT NOT NULL DEFAULT ''",
        "experience_min_years": "REAL",
        "experience_max_years": "REAL",
        "location_source": "TEXT NOT NULL DEFAULT ''",
        "detected_lag_minutes": "INTEGER",
        "alertable": "INTEGER NOT NULL DEFAULT 1",
        "notified_at": "TEXT",
        "dedupe_key": "TEXT NOT NULL DEFAULT ''",
        "duplicate_of": "TEXT",
        "detail_fetched_at": "TEXT",
    },
    "source_runs": {
        "baseline": "INTEGER NOT NULL DEFAULT 0",
    },
}


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def migrate_schema(conn: sqlite3.Connection) -> None:
    """Additive migrations for databases created before v2.

    ``CREATE TABLE IF NOT EXISTS`` never alters an existing table, so every new
    column is applied explicitly here.  All migrations are idempotent.
    """
    for table, columns in COLUMN_MIGRATIONS.items():
        existing = _table_columns(conn, table)
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS postings_alert_idx ON postings(alertable, notified_at)"
    )
    conn.commit()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    migrate_schema(conn)
    conn.commit()


def start_run(conn: sqlite3.Connection, run_id: str, started_at: str, total: int) -> None:
    conn.execute(
        "INSERT INTO runs (id, started_at, status, sources_total) VALUES (?, ?, 'running', ?)",
        (run_id, started_at, total),
    )
    conn.commit()


def record_source(conn: sqlite3.Connection, run_id: str, result, *, baseline: bool = False) -> None:
    conn.execute(
        """
        INSERT INTO source_runs
            (run_id, source, board, company, status, jobs, total, pages,
             exhausted, baseline, error, duration_ms)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(run_id, source, board) DO UPDATE SET
            status=excluded.status, jobs=excluded.jobs, total=excluded.total,
            pages=excluded.pages, exhausted=excluded.exhausted,
            baseline=excluded.baseline,
            error=excluded.error, duration_ms=excluded.duration_ms
        """,
        (
            run_id, result.source, result.board, result.company, result.status,
            len(result.jobs), result.total, result.pages,
            1 if result.exhausted else 0, 1 if baseline else 0,
            result.error[:2000], result.duration_ms,
        ),
    )
    conn.commit()


def _row_for_job(job: Job, verdict, run_id: str, now: str, *, alertable: bool = True) -> dict[str, Any]:
    row = job.to_row()
    row.update({
        "eligible": 1 if verdict.eligible else 0,
        "eligibility_reason": verdict.reason,
        "singapore": 1 if verdict.singapore else 0,
        "full_time": 1 if verdict.full_time else 0,
        "entry_band": 1 if verdict.entry_band else 0,
        "target_domain": 1 if verdict.target_domain else 0,
        "entry_confidence": getattr(verdict, "confidence", ""),
        "entry_evidence_quote": getattr(verdict, "evidence_quote", ""),
        "entry_evidence_hash": getattr(verdict, "evidence_hash", ""),
        "experience_min_years": getattr(verdict, "experience_min_years", None),
        "experience_max_years": getattr(verdict, "experience_max_years", None),
        "posted_at_raw": getattr(job, "posted_at_raw", "") or job.posted_at,
        "posted_at_estimated": 1 if getattr(job, "posted_at_estimated", False) else 0,
        "location_source": getattr(job, "location_source", ""),
        "detected_lag_minutes": (
            detection_lag_minutes(job.posted_at, now)
            if job.posted_at else getattr(job, "detected_lag_minutes", None)
        ),
        "alertable": 1 if alertable else 0,
        "dedupe_key": getattr(job, "dedupe_key", ""),
        "first_seen_at": now,
        "first_seen_run": run_id,
        "last_seen_at": now,
        "last_verified_at": now,
        "raw_json": json.dumps(job.raw, ensure_ascii=False)[:20000],
    })
    return row


def upsert_jobs(
    conn: sqlite3.Connection,
    jobs: Iterable[Job],
    run_id: str,
    now: str,
    *,
    alertable: bool = True,
) -> tuple[list[str], list[str]]:
    """Insert/refresh postings; return (new_keys, reopened_keys).

    A key already present and open is only refreshed.  A key present but closed
    is reopened and counted as new again, so a reposted role is not lost.
    ``alertable=False`` is used for the first scan of a newly discovered board:
    the postings are indexed, but they are historical baseline, not alerts.
    """
    new_keys: list[str] = []
    reopened: list[str] = []
    for job in jobs:
        verdict = evaluate(job)
        row = _row_for_job(job, verdict, run_id, now, alertable=alertable)
        existing = conn.execute(
            "SELECT key, closed_at, first_seen_run FROM postings WHERE key = ?",
            (job.key,),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO postings (
                    key, source, board, external_id, company, title, location,
                    url, description, description_hash, posted_at, posted_at_raw,
                    posted_at_estimated, employment_type, remote, eligible,
                    eligibility_reason, singapore, full_time, entry_band,
                    target_domain, entry_confidence, entry_evidence_quote,
                    entry_evidence_hash, experience_min_years,
                    experience_max_years, location_source, detected_lag_minutes,
                    alertable, dedupe_key, first_seen_at, first_seen_run,
                    last_seen_at, last_verified_at, miss_count, reopen_count,
                    raw_json
                ) VALUES (
                    :key, :source, :board, :external_id, :company, :title, :location,
                    :url, :description, :description_hash, :posted_at, :posted_at_raw,
                    :posted_at_estimated, :employment_type, :remote, :eligible,
                    :eligibility_reason, :singapore, :full_time, :entry_band,
                    :target_domain, :entry_confidence, :entry_evidence_quote,
                    :entry_evidence_hash, :experience_min_years,
                    :experience_max_years, :location_source, :detected_lag_minutes,
                    :alertable, :dedupe_key, :first_seen_at, :first_seen_run,
                    :last_seen_at, :last_verified_at, 0, 0, :raw_json
                )
                """,
                row,
            )
            new_keys.append(job.key)
        elif existing["closed_at"]:
            conn.execute(
                """
                UPDATE postings SET
                    company=:company,
                    title=CASE WHEN :title != '' THEN :title ELSE title END,
                    location=CASE WHEN :location != '' THEN :location ELSE location END,
                    url=CASE WHEN :url != '' THEN :url ELSE url END,
                    description=CASE WHEN :description != '' THEN :description ELSE description END,
                    description_hash=CASE WHEN :description != '' THEN :description_hash ELSE description_hash END,
                    posted_at=CASE WHEN :posted_at != '' THEN :posted_at ELSE posted_at END,
                    posted_at_raw=CASE WHEN :posted_at_raw != '' THEN :posted_at_raw ELSE posted_at_raw END,
                    posted_at_estimated=CASE WHEN :posted_at != '' THEN :posted_at_estimated ELSE posted_at_estimated END,
                    employment_type=CASE WHEN :employment_type != '' THEN :employment_type ELSE employment_type END,
                    remote=:remote, eligible=:eligible,
                    eligibility_reason=:eligibility_reason, singapore=:singapore,
                    full_time=:full_time, entry_band=:entry_band,
                    target_domain=:target_domain,
                    entry_confidence=:entry_confidence,
                    entry_evidence_quote=:entry_evidence_quote,
                    entry_evidence_hash=:entry_evidence_hash,
                    experience_min_years=COALESCE(:experience_min_years, experience_min_years),
                    experience_max_years=COALESCE(:experience_max_years, experience_max_years),
                    location_source=CASE WHEN :location_source != '' THEN :location_source ELSE location_source END,
                    detected_lag_minutes=COALESCE(:detected_lag_minutes, detected_lag_minutes),
                    alertable=:alertable,
                    dedupe_key=CASE WHEN :dedupe_key != '' THEN :dedupe_key ELSE dedupe_key END,
                    first_seen_at=:first_seen_at, first_seen_run=:first_seen_run,
                    last_seen_at=:last_seen_at, last_verified_at=:last_verified_at,
                    closed_at=NULL, closed_reason=NULL, miss_count=0,
                    reopen_count=reopen_count+1, raw_json=:raw_json
                WHERE key=:key
                """,
                row,
            )
            new_keys.append(job.key)
            reopened.append(job.key)
        else:
            conn.execute(
                """
                UPDATE postings SET
                    company=:company,
                    title=CASE WHEN :title != '' THEN :title ELSE title END,
                    location=CASE WHEN :location != '' THEN :location ELSE location END,
                    url=CASE WHEN :url != '' THEN :url ELSE url END,
                    description=CASE WHEN :description != '' THEN :description ELSE description END,
                    description_hash=CASE WHEN :description != '' THEN :description_hash ELSE description_hash END,
                    posted_at=CASE WHEN :posted_at != '' THEN :posted_at ELSE posted_at END,
                    posted_at_raw=CASE WHEN :posted_at_raw != '' THEN :posted_at_raw ELSE posted_at_raw END,
                    posted_at_estimated=CASE WHEN :posted_at != '' THEN :posted_at_estimated ELSE posted_at_estimated END,
                    employment_type=CASE WHEN :employment_type != '' THEN :employment_type ELSE employment_type END,
                    remote=:remote, eligible=:eligible,
                    eligibility_reason=:eligibility_reason, singapore=:singapore,
                    full_time=:full_time, entry_band=:entry_band,
                    target_domain=:target_domain,
                    entry_confidence=:entry_confidence,
                    entry_evidence_quote=:entry_evidence_quote,
                    entry_evidence_hash=:entry_evidence_hash,
                    experience_min_years=COALESCE(:experience_min_years, experience_min_years),
                    experience_max_years=COALESCE(:experience_max_years, experience_max_years),
                    location_source=CASE WHEN :location_source != '' THEN :location_source ELSE location_source END,
                    detected_lag_minutes=COALESCE(:detected_lag_minutes, detected_lag_minutes),
                    dedupe_key=CASE WHEN :dedupe_key != '' THEN :dedupe_key ELSE dedupe_key END,
                    last_seen_at=:last_seen_at, last_verified_at=:last_verified_at,
                    miss_count=0, raw_json=:raw_json
                WHERE key=:key
                """,
                row,
            )
    conn.commit()
    return new_keys, reopened


def mark_missing(
    conn: sqlite3.Connection,
    source: str,
    board: str,
    verified_before: str,
    now: str,
    close_after: int = 2,
) -> int:
    """Increment misses for unseen postings on a fully-enumerated board.

    A role is closed only after ``close_after`` consecutive successful scans
    omit it, which protects against a transient partial listing.
    """
    rows = conn.execute(
        """
        SELECT key, miss_count FROM postings
        WHERE source=? AND board=? AND closed_at IS NULL
          AND last_verified_at < ?
        """,
        (source, board, verified_before),
    ).fetchall()
    closed = 0
    for row in rows:
        miss = int(row["miss_count"]) + 1
        if miss >= close_after:
            conn.execute(
                "UPDATE postings SET miss_count=?, closed_at=?, closed_reason='not_listed' WHERE key=?",
                (miss, now, row["key"]),
            )
            closed += 1
        else:
            conn.execute(
                "UPDATE postings SET miss_count=? WHERE key=?",
                (miss, row["key"]),
            )
    conn.commit()
    return closed


def finish_run(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    finished_at: str,
    status: str,
    sources_total: int,
    sources_ok: int,
    sources_partial: int,
    sources_failed: int,
    postings_seen: int,
    new_postings: int,
    closed_postings: int,
    coverage_pct: float,
    error: str = "",
) -> None:
    conn.execute(
        """
        UPDATE runs SET finished_at=?, status=?, sources_total=?, sources_ok=?,
            sources_partial=?, sources_failed=?, postings_seen=?, new_postings=?,
            closed_postings=?, coverage_pct=?, error=?
        WHERE id=?
        """,
        (
            finished_at, status, sources_total, sources_ok, sources_partial,
            sources_failed, postings_seen, new_postings, closed_postings,
            coverage_pct, error[:2000], run_id,
        ),
    )
    conn.commit()


def new_postings(conn: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT * FROM postings WHERE first_seen_run=?
        ORDER BY eligible DESC, company, title, key
        """,
        (run_id,),
    ).fetchall()


def source_results(conn: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT * FROM source_runs WHERE run_id=?
        ORDER BY status, company, source, board
        """,
        (run_id,),
    ).fetchall()


def open_count(conn: sqlite3.Connection) -> int:
    return int(conn.execute(
        "SELECT COUNT(*) FROM postings WHERE closed_at IS NULL"
    ).fetchone()[0])


def eligible_open_count(conn: sqlite3.Connection) -> int:
    return int(conn.execute(
        "SELECT COUNT(*) FROM postings WHERE closed_at IS NULL AND eligible=1"
    ).fetchone()[0])


def last_run(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM runs ORDER BY started_at DESC LIMIT 1"
    ).fetchone()


def upsert_discovered_board(conn: sqlite3.Connection, record: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO discovered_boards
            (adapter, board, company, careers_url, source_url, query,
             first_seen_at, last_seen_at, validated, job_count, status)
        VALUES (:adapter, :board, :company, :careers_url, :source_url, :query,
                :now, :now, :validated, :job_count, :status)
        ON CONFLICT(adapter, board) DO UPDATE SET
            company=excluded.company, careers_url=excluded.careers_url,
            source_url=excluded.source_url, query=excluded.query,
            last_seen_at=excluded.last_seen_at, validated=excluded.validated,
            job_count=excluded.job_count, status=excluded.status
        """,
        {**record, "now": record.get("now") or record["last_seen_at"]},
    )
    conn.commit()


def get_board(conn: sqlite3.Connection, source: str, board: str):
    return conn.execute(
        "SELECT * FROM boards WHERE source=? AND board=?", (source, board)
    ).fetchone()


def upsert_board(
    conn: sqlite3.Connection,
    *,
    source: str,
    board: str,
    company: str,
    now: str,
    enabled: bool = True,
    required: bool = False,
    auto: bool = False,
    tier: str = "warm",
    poll_interval_minutes: int = 120,
    careers_url: str = "",
    discovered_from: str = "",
    params: dict[str, Any] | None = None,
) -> None:
    """Register or refresh a board without touching its health counters."""
    conn.execute(
        """
        INSERT INTO boards
            (source, board, company, enabled, required, auto, tier,
             poll_interval_minutes, careers_url, discovered_from, params_json,
             first_seen_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source, board) DO UPDATE SET
            company=excluded.company,
            enabled=excluded.enabled,
            required=excluded.required,
            auto=excluded.auto,
            tier=excluded.tier,
            poll_interval_minutes=excluded.poll_interval_minutes,
            careers_url=CASE WHEN excluded.careers_url != '' THEN excluded.careers_url ELSE boards.careers_url END,
            discovered_from=CASE WHEN excluded.discovered_from != '' THEN excluded.discovered_from ELSE boards.discovered_from END,
            params_json=CASE WHEN excluded.params_json != '{}' THEN excluded.params_json ELSE boards.params_json END
        """,
        (
            source, board, company, 1 if enabled else 0, 1 if required else 0,
            1 if auto else 0, tier, max(1, int(poll_interval_minutes)),
            careers_url, discovered_from,
            json.dumps(params or {}, ensure_ascii=False, sort_keys=True), now,
        ),
    )
    conn.commit()


def record_board_result(conn: sqlite3.Connection, spec, result, now: str) -> bool:
    """Record one board attempt; return True when this was its first success."""
    previous = get_board(conn, spec.adapter, spec.board)
    first_ok = previous["first_ok_at"] if previous else None
    baseline = result.ok and not first_ok
    sg_count = sum(
        1 for job in result.jobs
        if SG_RE.search(job.location) or SG_RE.search(job.title)
    )
    row = conn.execute(
        "SELECT COUNT(*) FROM postings WHERE source=? AND board=? "
        "AND closed_at IS NULL AND eligible=1",
        (spec.adapter, spec.board),
    ).fetchone()
    eligible_count = int(row[0]) if row else 0
    failures = 0 if result.ok else int((previous["consecutive_failures"] if previous else 0) or 0) + 1
    conn.execute(
        """
        INSERT INTO boards
            (source, board, company, enabled, required, auto, tier,
             poll_interval_minutes, careers_url, discovered_from, params_json,
             first_seen_at, first_ok_at, last_attempt_at, last_ok_at, last_error,
             last_job_count, last_sg_count, last_eligible_count,
             consecutive_failures)
        VALUES (?, ?, ?, 1, ?, 0, ?, 120, ?, '', '{}', ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source, board) DO UPDATE SET
            last_attempt_at=excluded.last_attempt_at,
            last_ok_at=CASE WHEN excluded.last_ok_at != '' THEN excluded.last_ok_at ELSE boards.last_ok_at END,
            first_ok_at=COALESCE(boards.first_ok_at, excluded.first_ok_at),
            last_error=excluded.last_error,
            last_job_count=excluded.last_job_count,
            last_sg_count=excluded.last_sg_count,
            last_eligible_count=excluded.last_eligible_count,
            consecutive_failures=excluded.consecutive_failures
        """,
        (
            spec.adapter, spec.board, spec.company,
            1 if spec.required else 0, spec.tier,
            spec.careers_url, now,
            now if result.ok else None,
            now,
            now if result.ok else None,
            result.error[:2000],
            len(result.jobs), sg_count, eligible_count, failures,
        ),
    )
    if failures >= 3:
        conn.execute(
            "UPDATE boards SET enabled=0, last_error=? "
            "WHERE source=? AND board=? AND auto=1",
            (
                (result.error or "repeated failures")[:1900]
                + " [auto-disabled after 3 failures]",
                spec.adapter, spec.board,
            ),
        )
    conn.commit()
    return baseline


def auto_board_specs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM boards WHERE auto=1 AND enabled=1 ORDER BY tier, company, source, board"
    ).fetchall()
    return [dict(row) for row in rows]


def upsert_lead(conn: sqlite3.Connection, record: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO leads
            (lead_key, channel, company, title, location, url, posted_at,
             ats_source, board_source, board, status, confidence,
             first_seen_at, last_seen_at, notified_at, raw_json)
        VALUES
            (:lead_key, :channel, :company, :title, :location, :url, :posted_at,
             :ats_source, :board_source, :board, :status, :confidence,
             :first_seen_at, :last_seen_at, :notified_at, :raw_json)
        ON CONFLICT(lead_key) DO UPDATE SET
            last_seen_at=excluded.last_seen_at,
            status=excluded.status,
            confidence=excluded.confidence,
            board_source=excluded.board_source,
            board=excluded.board,
            url=CASE WHEN excluded.url != '' THEN excluded.url ELSE leads.url END,
            raw_json=excluded.raw_json
        """,
        record,
    )
    conn.commit()


def mark_leads_deduped(conn: sqlite3.Connection) -> int:
    """Mark leads already represented by a live direct posting."""
    before = conn.total_changes
    conn.execute(
        """
        UPDATE leads SET status='deduped'
        WHERE status IN ('new','promoted')
          AND (
            (url != '' AND EXISTS (
                SELECT 1 FROM postings p
                WHERE p.url=leads.url AND p.closed_at IS NULL))
            OR (company != '' AND title != '' AND EXISTS (
                SELECT 1 FROM postings p
                WHERE lower(p.company)=lower(leads.company)
                  AND lower(p.title)=lower(leads.title)
                  AND p.closed_at IS NULL))
          )
        """
    )
    conn.commit()
    return conn.total_changes - before


def unresolved_leads(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT * FROM leads
        WHERE status IN ('new','unresolved') AND board=''
        ORDER BY first_seen_at DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()


def alert_exists(conn: sqlite3.Connection, alert_key: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM alerts WHERE alert_key=?", (alert_key,)
    ).fetchone() is not None


def record_alert(
    conn: sqlite3.Connection,
    *,
    alert_key: str,
    run_id: str,
    channel: str,
    sent_at: str,
    posting_key: str = "",
    lead_key: str = "",
    payload: str = "",
) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO alerts
            (alert_key, run_id, posting_key, lead_key, channel, sent_at, payload)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (alert_key, run_id, posting_key or None, lead_key or None, channel, sent_at, payload[:20000]),
    )
    conn.commit()


def mark_notified(conn: sqlite3.Connection, keys: list[str], now: str) -> None:
    for key in keys:
        conn.execute("UPDATE postings SET notified_at=? WHERE key=?", (now, key))
    conn.commit()
