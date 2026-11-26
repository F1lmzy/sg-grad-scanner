from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import alert_exists, mark_notified, record_alert


def _md(value: Any, limit: int = 180) -> str:
    text = str(value or "").replace("\n", " ").strip()
    text = text.replace("[", "(").replace("]", ")")
    return text[:limit]


def _alert_key(kind: str, key: str) -> str:
    return hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:24]


def _row_line(row) -> str:
    confidence = row["entry_confidence"] or "confirmed"
    evidence = row["entry_evidence_quote"] or ""
    suffix = f" — JD: “{_md(evidence, 120)}”" if evidence else ""
    posted = row["posted_at"] or "date not stated"
    lag = row["detected_lag_minutes"]
    lag_text = f" · detected {lag} min after posting" if lag is not None else ""
    return (
        f"- **[{_md(row['company'])}: {_md(row['title'])}]({row['url']})**  \n"
        f"  {_md(row['location']) or 'location not stated'} · {posted}{lag_text} · "
        f"`{row['source']}` · {confidence}{suffix}"
    )


def build_alert_markdown(run: dict[str, Any], rows: list, leads: list, *, max_alerts: int = 20) -> str:
    lines = [
        f"## New entry-level roles — {run.get('finished_at') or run.get('started_at')}",
        f"**{len(rows)} confirmed role(s), {len(leads)} unresolved lead(s).**",
        "",
    ]
    for row in rows[:max_alerts]:
        lines.append(_row_line(row))
    if len(rows) > max_alerts:
        lines.append(f"- … and {len(rows) - max_alerts} more (see JSON report)")
    if leads:
        lines.append("")
        lines.append("### Leads without a registered ATS")
        for lead in leads[:max_alerts]:
            lines.append(
                f"- **{_md(lead['company'])}: {_md(lead['title'])}** — "
                f"{_md(lead['location']) or 'Singapore'} · {lead['posted_at'] or 'date not stated'} "
                f"(`{lead['channel']}`; no employer ATS resolved yet)"
            )
    return "\n".join(lines).strip() + "\n"


def _post_webhook(url: str, markdown: str, payload: dict[str, Any]) -> bool:
    body = json.dumps({"text": markdown, "markdown": markdown, "payload": payload}).encode()
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return 200 <= response.status < 300
    except Exception:
        return False


def _desktop(markdown: str) -> None:
    binary = shutil.which("notify-send")
    if not binary:
        return
    try:
        subprocess.run(
            [binary, "Jobscan: new entry-level role", markdown[:800]],
            check=False, timeout=5,
        )
    except Exception:
        pass


def emit_alerts(
    conn,
    run: dict[str, Any],
    rows: list,
    leads: list,
    *,
    alert: bool,
    include_likely: bool = False,
    max_alerts: int = 20,
    now: str | None = None,
    stream=None,
    outbox_path: str = "",
) -> dict[str, int]:
    """Send alerts once per posting/lead and persist the dedupe markers.

    ``rows`` are the new postings for this run.  Only confirmed entry-level
    roles are alert-worthy by default; ``include_likely`` adds the review tier.
    """
    if not alert:
        return {"sent": 0, "skipped": 0, "failed": 0}
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    candidates = []
    seen_dedupe: set[str] = set()
    for row in rows:
        if not row["alertable"] or row["notified_at"]:
            continue
        confidence = row["entry_confidence"] or ""
        if confidence.startswith("likely"):
            if not include_likely:
                continue
        elif not row["eligible"]:
            continue
        dedupe = row["dedupe_key"] or row["key"]
        if dedupe in seen_dedupe:
            continue
        if alert_exists(conn, _alert_key("posting", row["key"])):
            continue
        seen_dedupe.add(dedupe)
        candidates.append(row)

    lead_candidates = []
    for lead in leads:
        if lead["notified_at"] or lead["status"] == "deduped":
            continue
        if alert_exists(conn, _alert_key("lead", lead["lead_key"])):
            continue
        lead_candidates.append(lead)

    markdown = build_alert_markdown(run, candidates, lead_candidates, max_alerts=max_alerts)
    if not candidates and not lead_candidates:
        return {"sent": 0, "skipped": 0, "failed": 0}

    webhook = os.environ.get("JOBSCAN_WEBHOOK_URL", "").strip()
    channel = "stdout"
    sent = 0
    failed = 0
    if webhook:
        if _post_webhook(webhook, markdown, {"run": run, "postings": [dict(r) for r in candidates]}):
            channel = "webhook"
        else:
            failed += 1
            channel = "stdout"
    if channel == "stdout":
        (stream or sys.stdout).write(markdown + "\n")
        sent = 1
    if os.environ.get("JOBSCAN_DESKTOP", "").strip() in {"1", "true", "yes"}:
        _desktop(markdown)
    if outbox_path:
        try:
            path = Path(outbox_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "sent_at": now,
                    "run_id": run.get("id"),
                    "markdown": markdown,
                    "postings": [row["key"] for row in candidates],
                    "leads": [lead["lead_key"] for lead in lead_candidates],
                }, ensure_ascii=False) + "\n")
        except OSError:
            pass

    for row in candidates:
        record_alert(
            conn,
            alert_key=_alert_key("posting", row["key"]),
            run_id=str(run.get("id") or ""),
            channel=channel,
            sent_at=now,
            posting_key=row["key"],
            payload=markdown,
        )
    mark_notified(conn, [row["key"] for row in candidates], now)

    for lead in lead_candidates:
        record_alert(
            conn,
            alert_key=_alert_key("lead", lead["lead_key"]),
            run_id=str(run.get("id") or ""),
            channel=channel,
            sent_at=now,
            lead_key=lead["lead_key"],
            payload=markdown,
        )
        conn.execute("UPDATE leads SET notified_at=? WHERE lead_key=?", (now, lead["lead_key"]))
    conn.commit()
    return {"sent": sent, "skipped": 0, "failed": failed}
