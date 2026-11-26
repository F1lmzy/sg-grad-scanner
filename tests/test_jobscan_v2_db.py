from __future__ import annotations

import sqlite3

from jobscan.config import SourceSpec
from jobscan.db import (
    alert_exists, connect, get_board, init_schema, mark_leads_deduped,
    new_postings, record_alert, record_board_result, start_run, upsert_board,
    upsert_jobs, upsert_lead,
)
from jobscan.models import FetchResult, Job


def _job(jid="1", title="Graduate Software Engineer", company="Acme"):
    return Job(source="greenhouse", board="acme", external_id=jid,
               company=company, title=title, location="Singapore",
               url=f"https://example.com/{jid}")


def test_migration_adds_v2_columns(tmp_path):
    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE postings (
            key TEXT PRIMARY KEY, source TEXT, board TEXT, external_id TEXT,
            company TEXT, title TEXT, location TEXT, url TEXT,
            description TEXT, description_hash TEXT, posted_at TEXT,
            employment_type TEXT, remote INTEGER, eligible INTEGER,
            eligibility_reason TEXT, singapore INTEGER, full_time INTEGER,
            entry_band INTEGER, target_domain INTEGER, first_seen_at TEXT,
            first_seen_run TEXT, last_seen_at TEXT, last_verified_at TEXT,
            closed_at TEXT, closed_reason TEXT, miss_count INTEGER,
            reopen_count INTEGER, raw_json TEXT
        )
    """)
    conn.commit()
    conn.close()

    conn = connect(path)
    init_schema(conn)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(postings)")}
    assert {"entry_confidence", "alertable", "detected_lag_minutes",
            "location_source", "dedupe_key"} <= columns
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='boards'").fetchone()
    conn.close()


def test_baseline_inserts_are_not_alertable(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    init_schema(conn)
    start_run(conn, "r1", "2026-01-01T00:00:00+00:00", 1)
    new, _ = upsert_jobs(conn, [_job("1")], "r1",
                         "2026-01-01T00:00:01+00:00", alertable=False)
    assert new == ["greenhouse:acme:1"]
    row = new_postings(conn, "r1")[0]
    assert row["alertable"] == 0
    conn.close()


def test_board_health_and_first_ok(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    init_schema(conn)
    spec = SourceSpec(company="Acme", adapter="greenhouse", board="acme",
                      required=True, tier="hot")
    upsert_board(conn, source="greenhouse", board="acme", company="Acme",
                 now="2026-01-01T00:00:00+00:00", tier="hot", required=True)
    result = FetchResult(source="greenhouse", board="acme", company="Acme",
                         jobs=[_job()], exhausted=True)
    baseline = record_board_result(conn, spec, result, "2026-01-01T00:00:01+00:00")
    assert baseline
    board = get_board(conn, "greenhouse", "acme")
    assert board["first_ok_at"]
    assert board["last_job_count"] == 1
    assert board["last_sg_count"] == 1
    conn.close()


def test_lead_dedupe_and_alert_marker(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    init_schema(conn)
    now = "2026-01-01T00:00:00+00:00"
    start_run(conn, "r1", now, 1)
    upsert_jobs(conn, [_job()], "r1", now)
    upsert_lead(conn, {
        "lead_key": "lead-1", "channel": "mcf", "company": "Acme",
        "title": "Graduate Software Engineer", "location": "Singapore",
        "url": "", "posted_at": "2026-01-01", "ats_source": "",
        "board_source": "", "board": "", "status": "new", "confidence": "confirmed_title",
        "first_seen_at": now, "last_seen_at": now, "notified_at": None, "raw_json": "{}",
    })
    assert mark_leads_deduped(conn) == 1
    assert conn.execute("SELECT status FROM leads WHERE lead_key='lead-1'").fetchone()[0] == "deduped"

    assert not alert_exists(conn, "a1")
    record_alert(conn, alert_key="a1", run_id="r1", channel="stdout", sent_at=now)
    assert alert_exists(conn, "a1")
    conn.close()


def test_report_keeps_baseline_out_of_alert_sections():
    from jobscan.report import render_markdown

    run = {"id": "r1", "started_at": "2026-01-01", "finished_at": "2026-01-01",
           "closed_postings": 0}
    row = {
        "source": "greenhouse", "board": "acme", "company": "Acme",
        "title": "Graduate Software Engineer", "location": "Singapore",
        "url": "https://x/1", "eligible": 1, "singapore": 1, "full_time": 1,
        "target_domain": 1, "entry_band": 1, "posted_at": "2026-01-01",
        "eligibility_reason": "eligible", "description": "",
        "entry_confidence": "confirmed_title", "entry_evidence_quote": "",
        "detected_lag_minutes": None, "alertable": 0, "notified_at": None,
        "dedupe_key": "d1",
    }
    text = render_markdown(run, [row], [], open_count=1, eligible_open=1)
    assert "New confirmed entry-level roles" not in text
    assert "Baseline indexed" in text
    row["alertable"] = 1
    text = render_markdown(run, [row], [], open_count=1, eligible_open=1)
    assert "New confirmed entry-level roles" in text
