#!/usr/bin/env python3
"""Idempotent queue and state machine for autonomous job applications."""

import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import registry_cli
import sg_ats_fetch as scanner

from .schema import ensure_schema
from .urls import normalize_url, url_origin as _url_origin

DB_PATH = Path(os.path.expanduser(
    os.environ.get("JOBSCAN_APPLY_DB", "~/jobscan/data/applications.sqlite3")
))
SENIOR = re.compile(r"\b(senior|principal|staff|director|head of|vice president|vp|manager)\b", re.I)
TARGET_DOMAIN = re.compile(scanner.DOMAINS.pattern + r"|data analyst|data engineer", re.I)
TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {"trk", "trackingid", "ref", "source"}
MAX_ATTEMPTS = 3

# Confirmation artifacts are anchored to the process temp dir, which is where
# registry_cli.make_run_dir() actually creates its dirs (tempfile.mkdtemp honours
# TMPDIR). This host sets TMPDIR to a private scratch dir, so anchoring on a
# hardcoded /tmp rejected the scanner's OWN run dirs and would have blocked the
# submitting -> submitted transition on every real submission. /tmp stays
# accepted as the default temp dir. The sg-grad-scanner- prefix check below is
# what actually proves the artifact came from a scanner run, not an arbitrary path.
RUN_DIR_BASES = tuple({Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve()})

# --- Description-based eligibility evidence ---------------------------------
# A title can be genuinely entry-band while containing no entry-band word at all
# ("Machinery Engineer": the JD states a Bachelor's floor and no experience
# requirement, but the title trips every keyword list). Rather than widen the
# vocabulary until it swallows non-target roles, a role whose title fails the
# entry-band keyword check may qualify on hash-pinned JD evidence instead. The
# evidence is a captured page in a private run dir plus a verbatim quote, so the
# claim is auditable rather than asserted.
DEGREE_FLOOR = re.compile(
    r"\bbachelor|\bdegree\b|b\.?\s?sc\b|b\.?\s?eng\b|bachelor'?s\b", re.I,
)
# Any stated years-of-experience floor disqualifies the evidence. Note this must
# not fire on "Minimum Bachelor Degree" (no digits) or on degree-only phrasing.
EXPERIENCE_REQUIRED = re.compile(
    r"(?:at least|minimum(?:\s+of)?|min\.?|requires?)\s*\d+\s*\+?\s*years?"
    r"|\b\d+\s*\+?\s*years?\s+(?:of\s+)?(?:relevant\s+|related\s+|proven\s+|working\s+|industry\s+)?experience"
    r"|\b\d+\s*[-\u2013to]{1,3}\s*\d+\s*years?\b",
    re.I,
)
# Unambiguous non-full-time signals, safe to test against a whole JD body.
JD_BODY_EXCLUDED = re.compile(
    r"\b(?:intern(?:ship)?|apprentice(?:ship)?|part[-\s]?time|co[-\s]?op)\b", re.I,
)


def _utc_now(now=None):
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value):
    return _utc_now(value).isoformat(timespec="seconds")


def _jd_evidence_allows(job, evidence):
    """Allow an entry-band role whose TITLE carries no entry-band word.

    Requires a hash-pinned page capture in a private scanner run dir plus a
    verbatim quote from it, so the exemption rests on auditable description text
    rather than an assertion. Hard exclusions (non-full-time, senior) are still
    applied to the title by _eligible() before this is reached.
    """
    if not isinstance(evidence, dict):
        return False, "not a full-time graduate/entry-level title"
    if evidence.get("no_experience_required") is not True:
        return False, "JD evidence must assert no_experience_required is true"
    artifact_raw = str(evidence.get("artifact_path") or "").strip()
    digest = str(evidence.get("artifact_sha256") or "").strip().lower()
    source_url = str(evidence.get("url") or "").strip()
    quote = str(evidence.get("evidence_quote") or "").strip()
    if not artifact_raw or not source_url or not quote:
        return False, "JD evidence is incomplete"

    artifact = Path(artifact_raw)
    if not any(artifact.is_relative_to(base) for base in RUN_DIR_BASES):
        return False, "JD evidence must live in a private run directory"
    if not any(part.startswith("sg-grad-scanner-") for part in artifact.parts):
        return False, "JD evidence is not in a scanner run directory"
    if not artifact.is_file():
        return False, "JD evidence artifact is missing"
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        return False, "JD evidence SHA-256 is required"

    raw_bytes = artifact.read_bytes()
    if hashlib.sha256(raw_bytes).hexdigest() != digest:
        return False, "JD evidence hash mismatch"
    text = raw_bytes.decode("utf-8", "replace")
    if len(text) < 800:
        return False, "JD evidence capture is too short to be a posting"
    if quote not in text:
        return False, "JD evidence quote is not present in the capture"
    if _url_origin(source_url) != _url_origin(job.get("url")):
        return False, "JD evidence URL is not bound to the job origin"

    if EXPERIENCE_REQUIRED.search(text):
        return False, "JD evidence shows a years-of-experience requirement"
    if JD_BODY_EXCLUDED.search(text):
        return False, "JD evidence indicates a non-full-time role"
    if SENIOR.search(quote) and not re.search(r"\b(junior|graduate|entry|associate)\b", quote, re.I):
        return False, "JD evidence indicates a senior role"
    if not DEGREE_FLOOR.search(quote):
        return False, "JD evidence must quote the stated degree floor"
    if not re.search(r"full[-\s]?time", text, re.I):
        return False, "JD evidence does not show a full-time schedule"
    return True, None


def _eligible(job):
    title = str(job.get("title") or "").strip()
    location = str(job.get("location") or "").strip()
    # Hard exclusions are decided on the title and cannot be overridden by
    # description evidence.
    if scanner.NON_FULL_TIME.search(title):
        return False, "not a full-time role"
    if SENIOR.search(title) and not re.search(r"\b(junior|graduate|entry|associate)\b", title, re.I):
        return False, "senior role"
    if not TARGET_DOMAIN.search(title):
        return False, "outside target technical domains"
    if not scanner.SG_HINT.search(location) and not scanner.SG_HINT.search(title):
        return False, "location is not explicitly Singapore"
    if scanner.is_full_time_grad(title):
        return True, None
    # Title carries no entry-band word; fall back to description evidence.
    return _jd_evidence_allows(job, job.get("jdexp"))


def _connect(db_path=None):
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=30000")
    ensure_schema(connection)
    return connection


def _row(row):
    return dict(row) if row is not None else None


def enqueue_jobs(jobs, db_path=None, validate_url=None, now=None):
    if not isinstance(jobs, list):
        raise ValueError("enqueue payload must be a JSON list")
    validator = validate_url or registry_cli.validate_careers_url
    timestamp = _iso(now)
    inserted = duplicates = 0
    rejected = []
    connection = _connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        for raw in jobs:
            try:
                if not isinstance(raw, dict):
                    raise ValueError("job must be a JSON object")
                company = str(raw.get("company") or "").strip()
                title = str(raw.get("title") or "").strip()
                location = str(raw.get("location") or "").strip()
                url = str(raw.get("url") or "").strip()
                if not company or not title or not url:
                    raise ValueError("company, title, and url are required")
                eligible, reason = _eligible(raw)
                if not eligible:
                    raise ValueError(reason)
                validator(url)
                posting_key = str(raw.get("posting_key") or "").strip() or None
                source_job_id = str(raw.get("job_id") or raw.get("id") or "").strip() or None
                if not source_job_id and posting_key:
                    source_job_id = posting_key
                dedup_key = (
                    f"id:{source_job_id}" if source_job_id
                    else f"url:{normalize_url(url)}"
                )
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO applications
                    (dedup_key, posting_key, source_job_id, company, title, location,
                     url, apply_url, normalized_url, source, ats, strategy,
                     priority, match_score, mode, readiness, missing_json,
                     resume_path, cover_letter_path, discovered_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        dedup_key, posting_key, source_job_id, company, title, location,
                        url, str(raw.get("apply_url") or "").strip() or None,
                        normalize_url(url),
                        str(raw.get("source") or "scanner"),
                        str(raw.get("ats") or "").strip(),
                        str(raw.get("strategy") or "").strip(),
                        int(raw.get("priority") or 0),
                        float(raw.get("match_score") or 0),
                        str(raw.get("mode") or "auto"),
                        float(raw.get("readiness") or 0),
                        json.dumps(raw.get("missing") or []),
                        str(raw.get("resume_path") or "").strip() or None,
                        str(raw.get("cover_letter_path") or "").strip() or None,
                        timestamp, timestamp,
                    ),
                )
                if cursor.rowcount:
                    inserted += 1
                else:
                    duplicates += 1
            except (TypeError, ValueError, OSError) as exc:
                rejected.append({
                    "company": str(raw.get("company") or "") if isinstance(raw, dict) else "",
                    "title": str(raw.get("title") or "") if isinstance(raw, dict) else "",
                    "reason": str(exc),
                })
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return {"inserted": inserted, "duplicates": duplicates, "rejected": rejected}


def _recover_stale(connection, now, stale_minutes):
    cutoff = _iso(_utc_now(now) - timedelta(minutes=stale_minutes))
    timestamp = _iso(now)
    connection.execute(
        """
        UPDATE applications
        SET status='blocked', claim_token=NULL, claimed_at=NULL,
            last_error='submission outcome uncertain after stale worker; verify receipt before requeue',
            updated_at=?
        WHERE status='claimed' AND submission_started_at IS NOT NULL
          AND submission_started_at < ?
        """,
        (timestamp, cutoff),
    )
    connection.execute(
        """
        UPDATE applications
        SET status='blocked', claim_token=NULL, claimed_at=NULL,
            last_error='maximum application attempts exhausted', updated_at=?
        WHERE status='claimed' AND submission_started_at IS NULL
          AND attempts >= ? AND claimed_at < ?
        """,
        (timestamp, MAX_ATTEMPTS, cutoff),
    )
    connection.execute(
        """
        UPDATE applications
        SET status='retry', claim_token=NULL, claimed_at=NULL,
            next_attempt_at=?, last_error='stale claim recovered', updated_at=?
        WHERE status='claimed' AND submission_started_at IS NULL
          AND attempts < ? AND claimed_at < ?
        """,
        (timestamp, timestamp, MAX_ATTEMPTS, cutoff),
    )


def claim_next(db_path=None, now=None, stale_minutes=45):
    moment = _utc_now(now)
    timestamp = _iso(moment)
    connection = _connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _recover_stale(connection, moment, stale_minutes)
        connection.execute(
            """UPDATE applications SET status='blocked',
               last_error='maximum application attempts exhausted', updated_at=?
               WHERE status IN ('pending','retry') AND attempts >= ?""",
            (timestamp, MAX_ATTEMPTS),
        )
        row = connection.execute(
            """
            SELECT * FROM applications
            WHERE status IN ('pending','retry')
              AND attempts < ?
              AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
            ORDER BY priority DESC, discovered_at ASC, id ASC
            LIMIT 1
            """,
            (MAX_ATTEMPTS, timestamp),
        ).fetchone()
        if row is None:
            connection.commit()
            return None
        token = secrets.token_urlsafe(24)
        connection.execute(
            """
            UPDATE applications
            SET status='claimed', attempts=attempts+1, claimed_at=?, claim_token=?,
                next_attempt_at=NULL, updated_at=?
            WHERE id=?
            """,
            (timestamp, token, timestamp, row["id"]),
        )
        claimed = connection.execute("SELECT * FROM applications WHERE id=?", (row["id"],)).fetchone()
        connection.commit()
        return _row(claimed)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_job(job_id, db_path=None):
    """Read one application row without mutating it."""
    connection = _connect(db_path)
    try:
        row = connection.execute(
            "SELECT * FROM applications WHERE id=?", (int(job_id),)
        ).fetchone()
        return _row(row) if row is not None else None
    finally:
        connection.close()


def set_resume_path(job_id, resume_path, db_path=None, now=None):
    """Record a tailored/selected resume path on an application row."""
    connection = _connect(db_path)
    try:
        cursor = connection.execute(
            "UPDATE applications SET resume_path=?, updated_at=? WHERE id=?",
            (str(resume_path), _iso(now), int(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError(f"application {job_id} not found")
        connection.commit()
    finally:
        connection.close()


def claim_job(job_id, db_path=None, now=None, stale_minutes=45):
    """Claim a specific queued application.

    ``claim_next`` is the normal worker path.  An agent task is keyed to one
    application, so it must claim that exact row without stealing a different
    job.  The same stale-claim recovery and attempt cap apply.
    """
    moment = _utc_now(now)
    timestamp = _iso(moment)
    connection = _connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _recover_stale(connection, moment, stale_minutes)
        row = connection.execute(
            """SELECT * FROM applications
               WHERE id=? AND status IN ('pending','retry') AND attempts < ?""",
            (int(job_id), MAX_ATTEMPTS),
        ).fetchone()
        if row is None:
            connection.commit()
            return None
        token = secrets.token_urlsafe(24)
        connection.execute(
            """UPDATE applications
               SET status='claimed', attempts=attempts+1, claimed_at=?,
                   claim_token=?, next_attempt_at=NULL, updated_at=?
               WHERE id=?""",
            (timestamp, token, timestamp, int(job_id)),
        )
        claimed = connection.execute(
            "SELECT * FROM applications WHERE id=?", (int(job_id),)
        ).fetchone()
        connection.commit()
        return _row(claimed)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _claimed_update(job_id, token, assignments, values, db_path=None, condition=""):
    connection = _connect(db_path)
    try:
        cursor = connection.execute(
            f"UPDATE applications SET {assignments} "
            f"WHERE id=? AND claim_token=? AND status='claimed' {condition}",
            (*values, int(job_id), token),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError("job is not claimed with this token")
        connection.commit()
    finally:
        connection.close()


def _validate_confirmation(row, evidence):
    if not isinstance(evidence, dict):
        raise ValueError("confirmation evidence must be a JSON object")
    if evidence.get("job_id") != row["source_job_id"]:
        raise ValueError("confirmation evidence is not bound to this job ID")
    kind = evidence.get("kind")
    if kind == "confirmation_page":
        final_url = str(evidence.get("final_url") or "")
        text = str(evidence.get("confirmation_text") or "")
        digest = str(evidence.get("artifact_sha256") or "")
        artifact = Path(str(evidence.get("artifact_path") or "")).resolve()
        if not final_url.startswith("https://"):
            raise ValueError("confirmation page requires an HTTPS final URL")
        if not re.search(
            r"thank you.{0,100}application|(?:we have )?received your application|"
            r"your application (?:has been|was|is) (?:received|submitted)|"
            r"application successfully submitted|"
            r"thanks? for your application|thank you for your interest|"
            r"successfully applied|your application is complete",
            text, re.I,
        ):
            raise ValueError("confirmation page text is not explicit")
        final_parts = urllib.parse.urlsplit(final_url)
        job_parts = urllib.parse.urlsplit(row["url"])
        final_origin = (
            final_parts.scheme.lower(), (final_parts.hostname or "").lower(), final_parts.port or 443,
        )
        job_origin = (
            job_parts.scheme.lower(), (job_parts.hostname or "").lower(), job_parts.port or 443,
        )
        if final_origin != job_origin:
            raise ValueError("confirmation URL is not bound to the queued job origin")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("confirmation artifact SHA-256 is required")
        if not artifact.is_file() or not any(artifact.is_relative_to(base) for base in RUN_DIR_BASES):
            raise ValueError("confirmation artifact must exist in a private run directory")
        if not any(part.startswith("sg-grad-scanner-") for part in artifact.parts):
            raise ValueError("confirmation artifact is not in a scanner run directory")
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != digest:
            raise ValueError("confirmation artifact hash mismatch")
        registry_cli.validate_careers_url(final_url)
    else:
        raise ValueError("unsupported confirmation evidence kind")
    return json.dumps(evidence, sort_keys=True)


def mark_submitted(job_id, token, confirmation, db_path=None, now=None):
    connection = _connect(db_path)
    try:
        row = connection.execute(
            "SELECT * FROM applications WHERE id=? AND claim_token=? AND status='claimed' "
            "AND submission_started_at IS NOT NULL",
            (int(job_id), token),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        raise ValueError("job has no authorized durable submission boundary")
    confirmation_json = _validate_confirmation(row, confirmation)
    timestamp = _iso(now)
    _claimed_update(
        job_id, token,
        "status='submitted', confirmation=?, submitted_at=?, updated_at=?, claim_token=NULL, claimed_at=NULL",
        (confirmation_json, timestamp, timestamp), db_path,
        condition="AND submission_started_at IS NOT NULL",
    )


def confirm_recorded_submission(job_id, evidence, db_path=None, now=None):
    """Complete a crashed submission from its recorded, re-validated evidence.

    For a row whose worker died after the submit click but before
    ``mark_submitted`` — stale recovery leaves it ``blocked``/``needs_review``
    with ``submission_started_at`` still set.  The evidence is re-validated
    exactly like ``mark_submitted`` (job-bound id, same-origin confirmation
    text, sha256 artifact in a scanner run dir), then recorded.  This never
    clicks anything: it turns "submitted but recorded as uncertain" into a
    deterministic completion, so a human never has to choose between a
    duplicate application and a lost receipt.
    """
    connection = _connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT * FROM applications
               WHERE id=? AND status IN ('blocked','needs_review')
                 AND submission_started_at IS NOT NULL AND claim_token IS NULL""",
            (int(job_id),),
        ).fetchone()
        if row is None:
            connection.rollback()
            raise ValueError("no crashed submission boundary to confirm")
        confirmation_json = _validate_confirmation(row, evidence)
        timestamp = _iso(now)
        cursor = connection.execute(
            """UPDATE applications
               SET status='submitted', confirmation=?, submitted_at=?, updated_at=?
               WHERE id=? AND status IN ('blocked','needs_review')
                 AND submission_started_at IS NOT NULL AND claim_token IS NULL""",
            (confirmation_json, timestamp, timestamp, int(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError("submission boundary changed while confirming")
        connection.commit()
    finally:
        connection.close()
    return {"status": "submitted", "id": int(job_id)}


def mark_submitting(job_id, token, db_path=None, now=None):
    timestamp = _iso(now)
    _claimed_update(
        job_id, token,
        "submission_started_at=?, updated_at=?",
        (timestamp, timestamp), db_path,
    )


def write_submission_authorization(job_id, token, output_path, db_path=None, now=None):
    mark_submitting(job_id, token, db_path=db_path, now=now)
    connection = _connect(db_path)
    try:
        row = connection.execute(
            "SELECT * FROM applications WHERE id=? AND claim_token=? AND status='claimed'",
            (int(job_id), token),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        raise ValueError("submission authorization could not be created")
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".submit-auth-", dir=target.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump({
                "id": row["id"], "claim_token": token,
                "normalized_url": row["normalized_url"],
                "submission_started_at": row["submission_started_at"],
                "db_path": str(db_path or DB_PATH),
            }, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def verify_submission_authorization(path, url):
    authorization = json.loads(Path(path).read_text())
    connection = _connect(authorization.get("db_path"))
    try:
        row = connection.execute(
            """SELECT * FROM applications WHERE id=? AND claim_token=?
               AND status='claimed' AND submission_started_at IS NOT NULL""",
            (authorization.get("id"), authorization.get("claim_token")),
        ).fetchone()
    finally:
        connection.close()
    if row is None or row["normalized_url"] != normalize_url(url):
        raise ValueError("submission authorization is stale or belongs to another job")
    return dict(row)


def mark_retry(job_id, token, reason, db_path=None, now=None):
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("retry reason is required")
    connection = _connect(db_path)
    try:
        row = connection.execute(
            """SELECT attempts FROM applications
               WHERE id=? AND claim_token=? AND status='claimed'
                 AND submission_started_at IS NULL""",
            (int(job_id), token),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        raise ValueError("job is not claimed with this token")
    timestamp = _iso(now)
    if row["attempts"] >= MAX_ATTEMPTS:
        _claimed_update(
            job_id, token,
            "status='blocked', last_error=?, updated_at=?, claim_token=NULL, claimed_at=NULL",
            ("maximum application attempts exhausted: " + reason, timestamp), db_path,
            "AND submission_started_at IS NULL",
        )
        return "blocked"
    delay = min(30 * (2 ** max(row["attempts"] - 1, 0)), 24 * 60)
    next_attempt = _iso(_utc_now(now) + timedelta(minutes=delay))
    _claimed_update(
        job_id, token,
        "status='retry', last_error=?, next_attempt_at=?, updated_at=?, claim_token=NULL, claimed_at=NULL",
        (reason, next_attempt, timestamp), db_path,
        "AND submission_started_at IS NULL",
    )
    return "retry"


def mark_blocked(job_id, token, reason, db_path=None, now=None):
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("block reason is required")
    _claimed_update(
        job_id, token,
        "status='blocked', last_error=?, updated_at=?, claim_token=NULL, claimed_at=NULL",
        (reason, _iso(now)), db_path,
    )


def mark_needs_review(job_id, token, reason, db_path=None, now=None):
    """Stop before submit, or flag an ambiguous post-submit outcome.

    This never retries.  A human must inspect the evidence and explicitly
    requeue (or confirm) the row.
    """
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("review reason is required")
    timestamp = _iso(now)
    _claimed_update(
        job_id, token,
        "status='needs_review', last_error=?, review_reason=?, updated_at=?, "
        "claim_token=NULL, claimed_at=NULL",
        (reason, reason, timestamp), db_path,
    )


def mark_expired(job_id, reason="posting is no longer open", db_path=None, now=None):
    connection = _connect(db_path)
    try:
        cursor = connection.execute(
            """UPDATE applications
               SET status='expired', last_error=?, updated_at=?
               WHERE id=? AND status IN ('pending','retry','needs_review')""",
            (str(reason), _iso(now), int(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError("job is not in a state that can expire")
        connection.commit()
    finally:
        connection.close()


def mark_skipped(job_id, reason, db_path=None, now=None):
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("skip reason is required")
    connection = _connect(db_path)
    try:
        cursor = connection.execute(
            """UPDATE applications
               SET status='skipped', last_error=?, updated_at=?
               WHERE id=? AND status='pending'""",
            (reason, _iso(now), int(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError("job is not pending")
        connection.commit()
    finally:
        connection.close()


def requeue_review(job_id, verified_no_submission=False, db_path=None, now=None):
    """Requeue a review row after a human checks it.

    If the durable submission boundary was crossed, the caller must explicitly
    confirm that no application was actually submitted; otherwise a duplicate is
    possible and the row stays in review.
    """
    connection = _connect(db_path)
    try:
        row = connection.execute(
            "SELECT * FROM applications WHERE id=?", (int(job_id),)
        ).fetchone()
        if row is None or row["status"] != "needs_review":
            raise ValueError("job is not in review")
        if row["submission_started_at"] and not verified_no_submission:
            raise ValueError(
                "submission boundary was crossed; verify the receipt and pass "
                "verified_no_submission=True before requeueing"
            )
        cursor = connection.execute(
            """UPDATE applications
               SET status='pending', last_error=NULL, review_reason=NULL,
                   next_attempt_at=NULL, claim_token=NULL, claimed_at=NULL,
                   submission_started_at=NULL, updated_at=?
               WHERE id=? AND status='needs_review'""",
            (_iso(now), int(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError("job is not in review")
        connection.commit()
    finally:
        connection.close()


def reset_attempt_budget(job_id, reason, db_path=None, now=None):
    """Operator escalation for the claim attempt cap.

    The cap exists so the auto worker stops and waits for a human decision.
    An explicit operator-approved submission of this exact row IS that
    decision, so the claim budget resets under the caller's audit.  The auto
    worker never calls this.  A row that crossed the submission boundary is
    refused here: it must go through receipt verification instead.
    """
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("reset reason is required")
    connection = _connect(db_path)
    try:
        cursor = connection.execute(
            """UPDATE applications
               SET attempts=0, last_error=NULL, updated_at=?
               WHERE id=? AND status IN ('pending','retry')
                 AND submission_started_at IS NULL""",
            (_iso(now), int(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError("job is not in a state that allows a budget reset")
        connection.commit()
    finally:
        connection.close()


def requeue_blocked(job_id, db_path=None, now=None):
    connection = _connect(db_path)
    try:
        cursor = connection.execute(
            """
            UPDATE applications
            SET status='pending', last_error=NULL, next_attempt_at=NULL,
                claim_token=NULL, claimed_at=NULL, submission_started_at=NULL,
                updated_at=?
            WHERE id=? AND status='blocked'
            """,
            (_iso(now), int(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise ValueError('job is not blocked')
        connection.commit()
    finally:
        connection.close()


def list_jobs(db_path=None, status=None):
    connection = _connect(db_path)
    try:
        if status:
            rows = connection.execute(
                "SELECT * FROM applications WHERE status=? ORDER BY id", (status,)
            ).fetchall()
        else:
            rows = connection.execute("SELECT * FROM applications ORDER BY id").fetchall()
        return [_row(row) for row in rows]
    finally:
        connection.close()


def _read_text(path):
    return Path(path).read_text().strip()


def _read_json(path):
    return json.loads(Path(path).read_text())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(DB_PATH))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    enqueue = sub.add_parser("enqueue")
    enqueue.add_argument("payload")
    sub.add_parser("claim")
    listing = sub.add_parser("list")
    listing.add_argument("--status")
    requeue = sub.add_parser("requeue")
    requeue.add_argument("job_id", type=int)
    submitting = sub.add_parser("submitting")
    submitting.add_argument("job_id", type=int)
    submitting.add_argument("token")
    submitting.add_argument("authorization_file")
    verify_auth = sub.add_parser("verify-authorization")
    verify_auth.add_argument("authorization_file")
    verify_auth.add_argument("url")
    for name in ("submitted", "retry", "blocked", "review"):
        command = sub.add_parser(name)
        command.add_argument("job_id", type=int)
        command.add_argument("token")
        command.add_argument("payload")
    expire = sub.add_parser("expire")
    expire.add_argument("job_id", type=int)
    expire.add_argument("payload", nargs="?", default="posting is no longer open")
    skip = sub.add_parser("skip")
    skip.add_argument("job_id", type=int)
    skip.add_argument("payload")
    requeue_review_cmd = sub.add_parser("requeue-review")
    requeue_review_cmd.add_argument("job_id", type=int)
    requeue_review_cmd.add_argument("--verified-no-submission", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "init":
        connection = _connect(args.db)
        connection.close()
        result = {"initialized": args.db}
    elif args.command == "enqueue":
        result = enqueue_jobs(json.loads(Path(args.payload).read_text()), db_path=args.db)
    elif args.command == "claim":
        result = claim_next(db_path=args.db)
    elif args.command == "list":
        result = list_jobs(db_path=args.db, status=args.status)
    elif args.command == "requeue":
        requeue_blocked(args.job_id, db_path=args.db)
        result = {"status": "pending", "id": args.job_id}
    elif args.command == "submitting":
        write_submission_authorization(
            args.job_id, args.token, args.authorization_file, db_path=args.db,
        )
        result = {"status": "submitting", "id": args.job_id}
    elif args.command == "verify-authorization":
        row = verify_submission_authorization(args.authorization_file, args.url)
        result = {"status": "authorized", "id": row["id"]}
    elif args.command == "submitted":
        mark_submitted(args.job_id, args.token, _read_json(args.payload), db_path=args.db)
        result = {"status": "submitted", "id": args.job_id}
    elif args.command == "retry":
        status = mark_retry(args.job_id, args.token, _read_text(args.payload), db_path=args.db)
        result = {"status": status, "id": args.job_id}
    elif args.command == "review":
        mark_needs_review(
            args.job_id, args.token, _read_text(args.payload), db_path=args.db,
        )
        result = {"status": "needs_review", "id": args.job_id}
    elif args.command == "expire":
        mark_expired(args.job_id, _read_text(args.payload), db_path=args.db)
        result = {"status": "expired", "id": args.job_id}
    elif args.command == "skip":
        mark_skipped(args.job_id, _read_text(args.payload), db_path=args.db)
        result = {"status": "skipped", "id": args.job_id}
    elif args.command == "requeue-review":
        requeue_review(
            args.job_id, verified_no_submission=args.verified_no_submission,
            db_path=args.db,
        )
        result = {"status": "pending", "id": args.job_id}
    else:
        mark_blocked(args.job_id, args.token, _read_text(args.payload), db_path=args.db)
        result = {"status": "blocked", "id": args.job_id}
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1:])
