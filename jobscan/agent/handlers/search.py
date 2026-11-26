"""Agentic search: resolve hard leads to employer-owned ATS boards.

The model is used for recall and for reading awkward careers pages.  It is
never trusted to write a board: every proposal is re-fetched through the real
adapter, checked for Singapore roles, and only then registered.
"""

from __future__ import annotations

import sqlite3
import time
import urllib.parse
from typing import Any

from ... import db as scan_db
from ...discovery import (
    Candidate,
    _is_agency,
    _is_aggregator,
    _register_candidate,
    extract_candidate,
    validate_candidate,
)
from ...http import HttpClient
from ..opencode import OpenCodeRun, extract_json_object
from .base import Prepared, TaskContext, compose_prompt, load_prompt


class SearchHandler:
    kind = "search"
    discovery_mode = "discover"

    def prepare(self, ctx: TaskContext) -> Prepared:
        config = ctx.config
        payload = ctx.payload
        discovery = (
            str(payload.get("mode") or "").strip().lower() == self.discovery_mode
        )
        leads = payload.get("leads")
        if not isinstance(leads, list) or not leads:
            # Discovery carries its own plan, so it never falls back to the
            # pending-lead queue and never skips on an empty batch.
            leads = (
                []
                if discovery
                else _pending_leads(config.scan_db, config.search.max_leads)
            )
        compact = [
            {
                "lead_key": str(item.get("lead_key") or ""),
                "company": str(item.get("company") or ""),
                "title": str(item.get("title") or ""),
                "location": str(item.get("location") or ""),
                "url": str(item.get("url") or ""),
                "ats_source": str(item.get("ats_source") or ""),
            }
            for item in leads
            if isinstance(item, dict)
        ]
        if not compact and not discovery:
            return Prepared(
                prompt="",
                agent=config.search_agent,
                skip_result={"accepted": 0, "reason": "no unresolved leads"},
            )
        task_input = {
            "today": time.strftime("%Y-%m-%d"),
            "mode": self.discovery_mode if discovery else "resolve",
            "location": "Singapore",
            "titles": list(payload.get("titles") or config.search.titles),
            "max_proposals": min(
                int(payload.get("max_proposals") or config.search.max_proposals),
                config.search.max_proposals,
            ),
            "leads": compact,
            "tool_contract": (
                {
                    "jobscan_search_pending": "list unresolved leads",
                    "jobscan_search_probe": "probe a company or URL and return its ATS board",
                    "jobscan_search_resolve": "resolve one lead_key end to end",
                    "jobscan_postings": "search what the scanner already tracks",
                }
                if not discovery
                else {
                    # Discovery is lead-independent: only tools that work
                    # without a lead queue belong in its contract.
                    "jobscan_search_probe": "probe a company or URL and return its ATS board",
                    "jobscan_postings": "search what the scanner already tracks",
                }
            ),
            "output_schema": {
                "proposals": [
                    {
                        "company": "employer name",
                        "url": "https://employer-owned-ats/job-or-board-url",
                        "ats": "optional adapter name",
                        "board": "optional adapter board id",
                        "evidence": "what you observed, one sentence",
                        "confidence": 0.0,
                    }
                ],
                "notes": "short operational note",
            },
        }
        if discovery:
            task_input["max_searches"] = max(
                1, int(payload.get("max_searches") or config.search.max_searches)
            )
            task_input["known_employers"] = _known_employers(config.scan_db)
        prompt = compose_prompt(
            load_prompt("search"),
            task_input,
            max_chars=config.max_prompt_chars,
        )
        ctx.log(
            "agent.prepare",
            {
                "mode": task_input["mode"],
                "leads": len(compact),
                "agent": config.search_agent,
            },
        )
        return Prepared(prompt=prompt, agent=config.search_agent, session_id=ctx.task.get("session_id") or "")

    def apply(self, ctx: TaskContext, run: OpenCodeRun) -> dict[str, Any]:
        if not run.ok:
            raise RuntimeError(f"search agent failed: {run.error or 'unknown error'}")
        text = run.final_text or run.text
        payload = extract_json_object(text, preferred_keys=("proposals", "boards"))
        if payload is None:
            raise ValueError("search agent returned no JSON object with proposals")
        raw = payload.get("proposals") or payload.get("boards") or []
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            raise TypeError("proposals must be a list")

        config = ctx.config
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()
        client = HttpClient(timeout=25, retries=1)
        conn = scan_db.connect(config.scan_db)
        scan_db.init_schema(conn)
        try:
            for index, item in enumerate(raw[: config.search.max_proposals]):
                if not isinstance(item, dict):
                    rejected.append({"index": index, "reason": "proposal is not an object"})
                    continue
                url = str(item.get("url") or "").strip()
                company = str(item.get("company") or "").strip()
                if not url:
                    rejected.append({"index": index, "reason": "missing url"})
                    continue
                candidate = extract_candidate(url, query=f"agent:{ctx.task_id}")
                host = urllib.parse.urlsplit(url).hostname or ""
                if (
                    candidate is None
                    and item.get("adapter")
                    and item.get("board")
                    and host
                    and not _is_aggregator(host)
                ):
                    candidate = Candidate(
                        adapter=str(item["adapter"]),
                        board=str(item["board"]),
                        company=company or "unknown",
                        source_url=url,
                        query=f"agent:{ctx.task_id}",
                    )
                if candidate is None:
                    rejected.append(
                        {"index": index, "url": url, "reason": "not a direct employer/ATS URL"}
                    )
                    continue
                if company:
                    candidate.company = company
                if _is_agency(candidate.company):
                    rejected.append(
                        {"index": index, "company": candidate.company, "reason": "agency, not employer"}
                    )
                    continue
                if candidate.key in seen_keys:
                    rejected.append(
                        {"index": index, "board": candidate.board, "reason": "duplicate proposal"}
                    )
                    continue
                seen_keys.add(candidate.key)
                try:
                    tracked = conn.execute(
                        "SELECT 1 FROM boards WHERE source=? AND board=? LIMIT 1",
                        (candidate.adapter, candidate.board),
                    ).fetchone()
                except sqlite3.Error:
                    tracked = None
                if tracked is not None:
                    # Re-running discovery must not duplicate or refresh a
                    # board the scanner already owns.
                    rejected.append(
                        {
                            "index": index,
                            "company": candidate.company,
                            "board": candidate.board,
                            "reason": "board already tracked",
                        }
                    )
                    continue
                try:
                    ok, jobs, error = validate_candidate(
                        candidate, client, require_sg=True
                    )
                except Exception as exc:  # noqa: BLE001 - a bad proposal must not kill the batch
                    ok, jobs, error = False, 0, f"{type(exc).__name__}: {exc}"
                if not ok or jobs < 1:
                    rejected.append(
                        {
                            "index": index,
                            "company": candidate.company,
                            "board": candidate.board,
                            "reason": (error or "no jobs")[:300],
                        }
                    )
                    continue
                _register_candidate(
                    conn,
                    candidate,
                    channel="agent",
                    query=f"agent:{ctx.task_id}",
                    now=now,
                    apply=True,
                )
                conn.commit()
                _mark_lead(conn, ctx.payload, candidate, now)
                accepted.append(
                    {
                        "company": candidate.company,
                        "adapter": candidate.adapter,
                        "board": candidate.board,
                        "url": candidate.source_url,
                        "jobs": jobs,
                    }
                )
                ctx.log(
                    "search.accepted",
                    {
                        "company": candidate.company,
                        "board": candidate.board,
                        "jobs": jobs,
                    },
                )
        finally:
            conn.close()

        result = {
            "accepted": accepted,
            "rejected": rejected,
            "proposals": len(raw),
            "notes": str(payload.get("notes") or "")[:1000],
        }
        result_path = ctx.write_json("result.json", result)
        ctx.artifact(result_path, "result")
        ctx.log("search.result", {"accepted": len(accepted), "rejected": len(rejected)})
        return result


def _pending_leads(db_path: Any, limit: int) -> list[dict[str, Any]]:
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                """SELECT * FROM leads
                   WHERE status IN ('new','unresolved') AND board=''
                   ORDER BY first_seen_at DESC LIMIT ?""",
                (max(1, int(limit)),),
            ).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows]
    except sqlite3.Error:
        return []


def _known_employers(db_path: Any, limit: int = 150) -> list[str]:
    """Employer names the scanner already tracks, so discovery avoids re-proposing them."""
    try:
        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute(
                """SELECT DISTINCT company FROM boards
                   WHERE company != '' ORDER BY company LIMIT ?""",
                (max(1, int(limit)),),
            ).fetchall()
        finally:
            conn.close()
        return [str(row[0]) for row in rows]
    except sqlite3.Error:
        return []


def _mark_lead(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    candidate: Candidate,
    now: str,
) -> None:
    leads = [item for item in payload.get("leads") or [] if isinstance(item, dict)]
    matches = [
        str(item.get("lead_key") or "")
        for item in leads
        if str(item.get("lead_key") or "")
        and (
            str(item.get("company") or "").casefold().strip()
            == candidate.company.casefold().strip()
            or str(item.get("url") or "").startswith(candidate.source_url)
        )
    ]
    try:
        if matches:
            conn.executemany(
                """UPDATE leads SET status='promoted', board_source=?, board=?,
                   last_seen_at=? WHERE lead_key=?""",
                [
                    (candidate.adapter, candidate.board, now, key)
                    for key in matches
                ],
            )
        elif not leads:
            conn.execute(
                """UPDATE leads SET status='promoted', board_source=?, board=?,
                   last_seen_at=? WHERE lower(company)=lower(?) AND status IN ('new','unresolved')""",
                (candidate.adapter, candidate.board, now, candidate.company),
            )
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
