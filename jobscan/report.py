from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .eligibility import evaluate
from .models import Job


def _sgt(value: Any) -> str:
    text = str(value or "")
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return stamp.astimezone(ZoneInfo("Asia/Singapore")).strftime("%Y-%m-%d %H:%M SGT")
    except (TypeError, ValueError):
        return text


def _md(value: Any, limit: int = 160) -> str:
    text = str(value or "").replace("\n", " ").strip()
    text = text.replace("[", "(").replace("]", ")")
    return text[:limit]


def _field(row, name: str, default=""):
    try:
        value = row[name]
    except (KeyError, IndexError):
        return default
    return default if value is None else value


def _job_from_row(row) -> Job:
    return Job(
        source=_field(row, "source"),
        board=_field(row, "board"),
        external_id=_field(row, "external_id"),
        company=_field(row, "company"),
        title=_field(row, "title"),
        location=_field(row, "location"),
        url=_field(row, "url"),
        description=_field(row, "description"),
        posted_at=_field(row, "posted_at"),
        employment_type=_field(row, "employment_type"),
    )


def _line(row, *, review: bool = False) -> str:
    job = _job_from_row(row)
    verdict = evaluate(job)
    reason = ""
    if review:
        reason = f" — held: {verdict.reason.replace('_', ' ')}"
    confidence = _field(row, "entry_confidence")
    evidence = _field(row, "entry_evidence_quote")
    meta = f" · {confidence}" if confidence else ""
    if evidence:
        meta += f" · JD: “{_md(evidence, 110)}”"
    lag = _field(row, "detected_lag_minutes", None)
    lag_text = f" · detected {lag} min after posting" if lag is not None else ""
    return (
        f"- **[{_md(row['company'])}: {_md(row['title'])}]({row['url']})**  \n"
        f"  {_md(row['location']) or 'location not stated'} · "
        f"{_md(row['posted_at']) or 'date not stated'}{lag_text} · "
        f"`{row['source']}`{meta}{reason}"
    )


def _lag_summary(new_rows) -> str:
    values = sorted(
        int(row["detected_lag_minutes"]) for row in new_rows
        if _field(row, "detected_lag_minutes", None) is not None
    )
    if not values:
        return "detection lag: no dated postings yet"
    median = values[len(values) // 2]
    p90 = values[min(len(values) - 1, int(len(values) * 0.9))]
    return f"detection lag: median {median} min, p90 {p90} min (n={len(values)})"


def render_markdown(
    run: dict[str, Any],
    new_rows: list,
    source_rows: list,
    *,
    open_count: int = 0,
    eligible_open: int = 0,
    leads: list = (),
    max_roles: int = 40,
) -> str:
    confirmed = [r for r in new_rows if r["eligible"] and _field(r, "alertable", 1)]
    likely = [
        r for r in new_rows
        if _field(r, "alertable", 1)
        and not r["eligible"] and str(_field(r, "entry_confidence")).startswith("likely")
    ]
    review = [
        r for r in new_rows
        if _field(r, "alertable", 1)
        and not r["eligible"] and r["singapore"] and r["full_time"]
        and r["target_domain"] and r["eligibility_reason"] == "entry_band_unconfirmed"
    ]
    baseline = [r for r in new_rows if not _field(r, "alertable", 1)]
    required = [r for r in source_rows if r["_required"]]
    optional_failed = [
        r for r in source_rows if not r["_required"] and r["status"] == "error"
    ]
    failed = [r for r in required if r["status"] == "error"]
    partial = [r for r in required if r["status"] == "partial"]
    total = len(required)
    ok = len(required) - len(failed) - len(partial)
    coverage = (ok / total * 100.0) if total else 0.0
    all_ok = sum(1 for r in source_rows if r["status"] == "ok")
    all_total = len(source_rows)

    lines = [
        f"## Scan: {_sgt(run.get('finished_at') or run.get('started_at'))}",
        f"**{len(new_rows)} new postings · {len(confirmed)} confirmed · "
        f"{len(likely)} likely · {len(review)} review · {len(baseline)} baseline · "
        f"{run.get('closed_postings', 0)} closed · "
        f"coverage {ok}/{total} required ({coverage:.0f}%), "
        f"{all_ok}/{all_total} all sources.**",
        "",
    ]
    if confirmed:
        lines.append("### New confirmed entry-level roles")
        lines.extend(_line(row) for row in confirmed[:max_roles])
        if len(confirmed) > max_roles:
            lines.append(f"- … and {len(confirmed) - max_roles} more (see JSON report)")
        lines.append("")
    if likely:
        lines.append("### New likely entry-level roles (review before applying)")
        lines.extend(_line(row, review=True) for row in likely[:max_roles])
        if len(likely) > max_roles:
            lines.append(f"- … and {len(likely) - max_roles} more (see JSON report)")
        lines.append("")
    if review:
        lines.append("### New target roles, entry band unconfirmed")
        lines.extend(_line(row, review=True) for row in review[:max_roles])
        if len(review) > max_roles:
            lines.append(f"- … and {len(review) - max_roles} more (see JSON report)")
        lines.append("")
    if leads:
        lines.append("### Entry-level leads without a registered ATS")
        for lead in leads[:max_roles]:
            lines.append(
                f"- **{_md(lead['company'])}: {_md(lead['title'])}** — "
                f"{_md(lead['location']) or 'Singapore'} · "
                f"{_md(lead['posted_at']) or 'date not stated'} "
                f"(`{lead['channel']}`; no employer ATS resolved yet)"
            )
        if len(leads) > max_roles:
            lines.append(f"- … and {len(leads) - max_roles} more (see JSON report)")
        lines.append("")
    if not confirmed and not likely and not review and not leads:
        lines.append("No new Singapore target roles. The next run will diff again.")
        lines.append("")
    if baseline:
        lines.append(
            f"Baseline indexed: **{len(baseline)}** historical postings from newly "
            f"registered boards (not alerted)."
        )
        lines.append("")
    lines.append(_lag_summary(new_rows))
    lines.append("")

    if failed or partial:
        lines.append("### Coverage problems")
        for row in (failed + partial)[:25]:
            label = "FAILED" if row["status"] == "error" else "PARTIAL"
            lines.append(
                f"- {label}: **{_md(row['company'])}** "
                f"(`{row['source']}:{row['board']}`) — {_md(row['error'] or 'incomplete listing', 240)}"
            )
        if len(failed + partial) > 25:
            lines.append(f"- … and {len(failed + partial) - 25} more")
        lines.append("")

    if optional_failed:
        names = ", ".join(sorted({r["company"] for r in optional_failed})[:4])
        lines.append(
            f"Optional sources without a usable feed: **{len(optional_failed)}** "
            f"({names}{', …' if len(optional_failed) > 4 else ''})."
        )
    lines.append(
        f"Open postings tracked: **{open_count}** "
        f"(**{eligible_open}** eligible). "
        f"Sources scanned: {len(source_rows)}."
    )
    return "\n".join(lines).strip() + "\n"


def build_json(
    run: dict[str, Any],
    new_rows: list,
    source_rows: list,
    *,
    open_count: int,
    eligible_open: int,
    leads: list = (),
) -> dict[str, Any]:
    return {
        "run": run,
        "counts": {
            "new": len(new_rows),
            "eligible": sum(1 for r in new_rows if r["eligible"]),
            "confirmed": sum(1 for r in new_rows if r["eligible"]),
            "likely": sum(
                1 for r in new_rows
                if not r["eligible"] and str(_field(r, "entry_confidence")).startswith("likely")
            ),
            "baseline": sum(1 for r in new_rows if not _field(r, "alertable", 1)),
            "open": open_count,
            "eligible_open": eligible_open,
            "leads_unresolved": len(leads),
        },
        "new": [dict(r) for r in new_rows],
        "leads": [dict(r) for r in leads],
        "sources": [dict(r) for r in source_rows],
    }


def write_reports(
    directory,
    run: dict[str, Any],
    new_rows: list,
    source_rows: list,
    *,
    open_count: int,
    eligible_open: int,
    leads: list = (),
    latest: bool = True,
) -> tuple[str, str]:
    from pathlib import Path

    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    markdown = render_markdown(run, new_rows, source_rows,
                               open_count=open_count, eligible_open=eligible_open,
                               leads=leads)
    payload = build_json(run, new_rows, source_rows,
                         open_count=open_count, eligible_open=eligible_open,
                         leads=leads)
    runs = path / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    run_id = str(run.get("id") or "latest")
    run_json = runs / f"{run_id}.json"
    run_json.write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    if latest:
        (path / "latest.md").write_text(markdown, encoding="utf-8")
        (path / "latest.json").write_text(
            json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
        )
        (runs / "latest.json").write_text(
            json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
        )
    return markdown, str(path / "latest.json" if latest else run_json)
