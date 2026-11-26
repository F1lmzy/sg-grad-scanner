from __future__ import annotations

from jobscan.db import (
    connect, finish_run, init_schema, mark_missing, new_postings,
    open_count, start_run, upsert_jobs,
)
from jobscan.models import Job


def _job(jid="1", title="Graduate Software Engineer", company="Acme"):
    return Job(source="greenhouse", board="acme", external_id=jid,
               company=company, title=title, location="Singapore",
               url=f"https://example.com/{jid}")


def test_upsert_is_idempotent_and_new_is_run_scoped(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    init_schema(conn)
    start_run(conn, "r1", "2026-01-01T00:00:00+00:00", 1)
    new, reopened = upsert_jobs(conn, [_job("1"), _job("2")], "r1",
                                "2026-01-01T00:00:01+00:00")
    assert sorted(new) == ["greenhouse:acme:1", "greenhouse:acme:2"]
    assert reopened == []
    assert len(new_postings(conn, "r1")) == 2

    start_run(conn, "r2", "2026-01-01T01:00:00+00:00", 1)
    new2, _ = upsert_jobs(conn, [_job("1"), _job("2")], "r2",
                          "2026-01-01T01:00:01+00:00")
    assert new2 == []
    assert len(new_postings(conn, "r2")) == 0
    assert open_count(conn) == 2


def test_role_closes_after_two_successful_misses_and_reopens(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    init_schema(conn)
    start_run(conn, "r1", "2026-01-01T00:00:00+00:00", 1)
    upsert_jobs(conn, [_job("1")], "r1", "2026-01-01T00:00:01+00:00")

    # First successful scan of the board omits the role: not closed yet.
    closed = mark_missing(conn, "greenhouse", "acme",
                          "2026-01-02T00:00:00+00:00",
                          "2026-01-02T00:00:01+00:00", close_after=2)
    assert closed == 0
    assert open_count(conn) == 1

    # Second miss closes it.
    closed = mark_missing(conn, "greenhouse", "acme",
                          "2026-01-03T00:00:00+00:00",
                          "2026-01-03T00:00:01+00:00", close_after=2)
    assert closed == 1
    assert open_count(conn) == 0

    # A repost reopens and is counted as new again.
    start_run(conn, "r4", "2026-01-04T00:00:00+00:00", 1)
    new, reopened = upsert_jobs(conn, [_job("1")], "r4",
                                "2026-01-04T00:00:01+00:00")
    assert new == ["greenhouse:acme:1"]
    assert reopened == ["greenhouse:acme:1"]
    assert open_count(conn) == 1


def test_finish_run_records_coverage(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    init_schema(conn)
    start_run(conn, "r1", "2026-01-01T00:00:00+00:00", 2)
    finish_run(conn, "r1", finished_at="2026-01-01T00:01:00+00:00",
               status="ok", sources_total=2, sources_ok=2,
               sources_partial=0, sources_failed=0, postings_seen=3,
               new_postings=2, closed_postings=0, coverage_pct=100.0)
    row = conn.execute("SELECT * FROM runs WHERE id='r1'").fetchone()
    assert row["status"] == "ok"
    assert row["coverage_pct"] == 100.0
    assert row["new_postings"] == 2


def test_list_only_refresh_does_not_erase_stored_detail(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    init_schema(conn)
    start_run(conn, "r1", "2026-01-01T00:00:00+00:00", 1)
    detailed = _job("1")
    detailed.location = "Singapore, Singapore"
    detailed.description = "Degree in Computer Science. No experience required."
    detailed.employment_type = "Full-time"
    upsert_jobs(conn, [detailed], "r1", "2026-01-01T00:00:01+00:00")

    start_run(conn, "r2", "2026-01-02T00:00:00+00:00", 1)
    list_only = _job("1")
    list_only.location = ""
    list_only.description = ""
    list_only.employment_type = ""
    upsert_jobs(conn, [list_only], "r2", "2026-01-02T00:00:01+00:00")

    row = conn.execute("SELECT * FROM postings WHERE key='greenhouse:acme:1'").fetchone()
    assert row["location"] == "Singapore, Singapore"
    assert "No experience required" in row["description"]
    assert row["employment_type"] == "Full-time"
    assert row["last_verified_at"].startswith("2026-01-02")
