"""Idempotent schema and migrations for the autonomous apply queue.

The queue deliberately lives in its own SQLite file: the scanner writes
``data/jobscan.sqlite3`` on a schedule and the apply worker must not contend
with it.  ``posting_key`` links a queue row back to the scanner without a
cross-database foreign key.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Iterable

from .urls import normalize_url

SCHEMA_VERSION = 1

# New queue rows use these statuses.  Older databases are rebuilt once because
# SQLite cannot alter a CHECK constraint in place.
STATUSES = (
    "pending", "claimed", "retry", "needs_review",
    "submitted", "blocked", "expired", "skipped",
)

_APPLICATIONS_TABLE = """
CREATE TABLE {table} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT NOT NULL UNIQUE,
    posting_key TEXT,
    source_job_id TEXT,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT NOT NULL,
    url TEXT NOT NULL,
    apply_url TEXT,
    normalized_url TEXT,
    source TEXT NOT NULL,
    ats TEXT NOT NULL DEFAULT '',
    strategy TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 0,
    match_score REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','claimed','retry','needs_review',
                         'submitted','blocked','expired','skipped')),
    mode TEXT NOT NULL DEFAULT 'auto',
    attempts INTEGER NOT NULL DEFAULT 0,
    readiness REAL NOT NULL DEFAULT 0,
    missing_json TEXT NOT NULL DEFAULT '[]',
    review_reason TEXT,
    current_step TEXT,
    policy_hash TEXT,
    resume_path TEXT,
    cover_letter_path TEXT,
    discovered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    next_attempt_at TEXT,
    claimed_at TEXT,
    claim_token TEXT,
    submission_started_at TEXT,
    last_error TEXT,
    confirmation TEXT,
    submitted_at TEXT,
    receipt_status TEXT NOT NULL DEFAULT 'none',
    last_artifact_id INTEGER
)
"""

_APPLICATIONS_COLUMNS: tuple[str, ...] = (
    "id", "dedup_key", "posting_key", "source_job_id", "company", "title",
    "location", "url", "apply_url", "normalized_url", "source", "ats",
    "strategy", "priority", "match_score", "status", "mode", "attempts",
    "readiness", "missing_json", "review_reason", "current_step", "policy_hash",
    "resume_path", "cover_letter_path", "discovered_at", "updated_at",
    "next_attempt_at", "claimed_at", "claim_token", "submission_started_at",
    "last_error", "confirmation", "submitted_at", "receipt_status",
    "last_artifact_id",
)

_APPLICATION_DEFAULTS: dict[str, Any] = {
    "posting_key": None, "source_job_id": None, "apply_url": None,
    "normalized_url": None, "ats": "", "strategy": "", "priority": 0,
    "match_score": 0.0, "status": "pending", "mode": "auto", "attempts": 0,
    "readiness": 0.0, "missing_json": "[]", "review_reason": None,
    "current_step": None, "policy_hash": None, "resume_path": None,
    "cover_letter_path": None, "next_attempt_at": None, "claimed_at": None,
    "claim_token": None, "submission_started_at": None, "last_error": None,
    "confirmation": None, "submitted_at": None, "receipt_status": "none",
    "last_artifact_id": None,
}

_OTHER_TABLES = """
CREATE TABLE IF NOT EXISTS application_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL,
    at TEXT NOT NULL,
    phase TEXT NOT NULL,
    action TEXT,
    target TEXT,
    result TEXT,
    detail_json TEXT,
    artifact_id INTEGER
);
CREATE INDEX IF NOT EXISTS application_events_app_idx
    ON application_events(application_id, at);

CREATE TABLE IF NOT EXISTS application_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL,
    field_key TEXT,
    label TEXT,
    value TEXT,
    value_source TEXT,
    confidence REAL,
    approved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS application_answers_app_idx
    ON application_answers(application_id);

CREATE TABLE IF NOT EXISTS application_artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    bytes INTEGER,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS application_artifacts_app_idx
    ON application_artifacts(application_id, kind);

CREATE TABLE IF NOT EXISTS portal_recipes (
    portal TEXT NOT NULL,
    version INTEGER NOT NULL,
    host_pattern TEXT,
    family TEXT,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate',
    success_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (portal, version)
);

CREATE TABLE IF NOT EXISTS email_receipts (
    message_id TEXT PRIMARY KEY,
    application_id INTEGER,
    sender_domain TEXT,
    subject_hash TEXT,
    received_at TEXT,
    classification TEXT,
    raw_ref TEXT
);
CREATE INDEX IF NOT EXISTS email_receipts_app_idx
    ON email_receipts(application_id);
"""


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _table_sql(conn: sqlite3.Connection, table: str) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return str(row[0] or "") if row else ""


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _needs_rebuild(conn: sqlite3.Connection) -> bool:
    if not _table_exists(conn, "applications"):
        return False
    sql = _table_sql(conn, "applications")
    if "needs_review" not in sql:
        return True
    existing = _columns(conn, "applications")
    return any(column not in existing for column in _APPLICATIONS_COLUMNS)


def _rebuild_applications(conn: sqlite3.Connection) -> None:
    existing = _columns(conn, "applications")
    conn.execute("DROP TABLE IF EXISTS applications_new")
    conn.execute(_APPLICATIONS_TABLE.format(table="applications_new"))
    rows = [dict(row) for row in conn.execute("SELECT * FROM applications")]
    for row in rows:
        payload: dict[str, Any] = {}
        for column in _APPLICATIONS_COLUMNS:
            if column in row:
                payload[column] = row[column]
            elif column in _APPLICATION_DEFAULTS:
                payload[column] = _APPLICATION_DEFAULTS[column]
        payload["normalized_url"] = normalize_url(payload.get("url") or "")
        if not payload.get("discovered_at"):
            payload["discovered_at"] = payload.get("updated_at") or ""
        if not payload.get("updated_at"):
            payload["updated_at"] = payload["discovered_at"]
        columns = list(_APPLICATIONS_COLUMNS)
        placeholders = ",".join("?" for _ in columns)
        conn.execute(
            f"INSERT INTO applications_new ({','.join(columns)}) VALUES ({placeholders})",
            tuple(payload.get(column) for column in columns),
        )
    conn.execute("DROP TABLE applications")
    conn.execute("ALTER TABLE applications_new RENAME TO applications")


def _dedupe(conn: sqlite3.Connection) -> None:
    duplicates = conn.execute(
        """SELECT normalized_url FROM applications
           WHERE normalized_url IS NOT NULL AND normalized_url <> ''
           GROUP BY normalized_url HAVING COUNT(*) > 1"""
    ).fetchall()
    for (normalized,) in duplicates:
        rows = [dict(row) for row in conn.execute(
            "SELECT * FROM applications WHERE normalized_url=? ORDER BY id", (normalized,)
        )]
        submitted = [row for row in rows if row["status"] == "submitted"]
        active = [row for row in rows if row["status"] == "claimed"]
        keeper = (submitted or active or rows)[0]
        status = keeper["status"]
        error = keeper.get("last_error")
        token = keeper.get("claim_token")
        claimed_at = keeper.get("claimed_at")
        if active and not submitted:
            status = "blocked"
            error = "legacy duplicate active claims merged; verify application status before requeue"
            token = claimed_at = None
        conn.execute(
            """UPDATE applications SET status=?, attempts=?, last_error=?,
               claim_token=?, claimed_at=? WHERE id=?""",
            (
                status,
                max(row.get("attempts") or 0 for row in rows),
                error, token, claimed_at, keeper["id"],
            ),
        )
        conn.executemany(
            "DELETE FROM applications WHERE id=?",
            [(row["id"],) for row in rows if row["id"] != keeper["id"]],
        )


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    existing = _columns(conn, "applications")
    additions = {
        "posting_key": "TEXT",
        "apply_url": "TEXT",
        "ats": "TEXT NOT NULL DEFAULT ''",
        "strategy": "TEXT NOT NULL DEFAULT ''",
        "match_score": "REAL NOT NULL DEFAULT 0",
        "mode": "TEXT NOT NULL DEFAULT 'auto'",
        "readiness": "REAL NOT NULL DEFAULT 0",
        "missing_json": "TEXT NOT NULL DEFAULT '[]'",
        "review_reason": "TEXT",
        "current_step": "TEXT",
        "policy_hash": "TEXT",
        "resume_path": "TEXT",
        "cover_letter_path": "TEXT",
        "receipt_status": "TEXT NOT NULL DEFAULT 'none'",
        "last_artifact_id": "INTEGER",
    }
    for column, ddl in additions.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE applications ADD COLUMN {column} {ddl}")


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create or upgrade the apply database. Safe to call on every connection."""
    if not _table_exists(conn, "applications"):
        conn.execute(_APPLICATIONS_TABLE.format(table="applications"))
    elif _needs_rebuild(conn):
        conn.execute("BEGIN IMMEDIATE")
        try:
            _rebuild_applications(conn)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    else:
        _add_missing_columns(conn)

    # Clean legacy duplicates before the unique index is created (older schemas
    # allowed a null/duplicate normalized_url; the queue migration handles that).
    _dedupe(conn)
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS applications_normalized_url_uq "
        "ON applications(normalized_url)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS applications_status_idx "
        "ON applications(status, next_attempt_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS applications_posting_idx "
        "ON applications(posting_key)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS applications_submitted_idx "
        "ON applications(submitted_at)"
    )
    conn.executescript(_OTHER_TABLES)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def describe(conn: sqlite3.Connection) -> dict[str, Any]:
    """Small diagnostic used by ``apply doctor``."""
    tables = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )]
    return {
        "version": conn.execute("PRAGMA user_version").fetchone()[0],
        "tables": tables,
        "applications": conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
        if "applications" in tables else 0,
    }
