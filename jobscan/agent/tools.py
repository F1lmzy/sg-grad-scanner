"""Typed, bounded tools exposed to the model over MCP.

Every tool is a thin wrapper around existing deterministic code.  There is no
``submit`` tool: submission is a supervisor decision made after validation, not
a model action.  Search tools validate before they register; apply tools can
inspect and mark for review but cannot file an application.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from ..apply import queue as apply_queue
from ..apply import runner as apply_runner
from ..apply.profile import Profile, ProfileError
from ..discovery import (
    Candidate,
    _is_agency,
    _register_candidate,
    extract_candidate,
    validate_candidate,
)
from ..http import HttpClient
from ..sources.careers_page import resolve_company
from ..sources.freehire import find_company_candidate
from .config import AgentConfig, load_config
from .handlers.apply import _compact_snapshot, _write_job_file, resolve_plan_values
from .handlers.base import profile_catalog


def _config(config: AgentConfig | None = None) -> AgentConfig:
    return config or load_config()


def _scan_conn(config: AgentConfig) -> sqlite3.Connection:
    from .. import db as scan_db

    conn = scan_db.connect(config.scan_db)
    scan_db.init_schema(conn)
    return conn


def _client() -> HttpClient:
    return HttpClient(timeout=25, retries=1)


def _scoped_application_id(application_id: int) -> int:
    """Reject cross-application writes from a task-scoped MCP server."""
    requested = int(application_id)
    scope = str(os.environ.get("JOBSCAN_TASK_APPLICATION_ID") or "").strip()
    if scope:
        try:
            allowed = int(scope)
        except ValueError:
            raise ValueError("task application scope is invalid") from None
        if requested != allowed:
            raise ValueError("application is outside this task's scope")
    return requested


def search_pending(limit: int = 12, config: AgentConfig | None = None) -> dict[str, Any]:
    config = _config(config)
    try:
        conn = _scan_conn(config)
        try:
            rows = conn.execute(
                """SELECT lead_key, channel, company, title, location, url, ats_source,
                          status, first_seen_at
                   FROM leads
                   WHERE status IN ('new','unresolved') AND board=''
                   ORDER BY first_seen_at DESC LIMIT ?""",
                (max(1, min(int(limit), 50)),),
            ).fetchall()
        finally:
            conn.close()
        return {"leads": [dict(row) for row in rows], "count": len(rows)}
    except sqlite3.Error as error:
        return {"error": f"scan database is not readable: {error}", "leads": []}


def _resolve(
    *,
    company: str = "",
    url: str = "",
    config: AgentConfig,
) -> tuple[Candidate | None, int, str]:
    if company and _is_agency(company):
        return None, 0, "staffing/recruitment agencies are not employers"
    client = _client()
    candidate: Candidate | None = None
    jobs = 0
    error = ""
    if url:
        candidate = extract_candidate(url)
        if candidate is None:
            candidate, jobs, error = resolve_company(
                company or _host_slug(url), client, careers_url=url
            )
    if candidate is None and company:
        found = find_company_candidate(company, client)
        if found is not None:
            candidate = found
        else:
            candidate, jobs, error = resolve_company(company, client)
    if candidate is None:
        return None, 0, error or "no ATS board could be resolved"
    if company:
        candidate.company = company
    if _is_agency(candidate.company):
        return None, 0, "staffing/recruitment agencies are not employers"
    # Re-run the Singapore check even when resolve_company already fetched the
    # board: its probe path does not require a local role.
    ok, jobs, error = validate_candidate(candidate, client, require_sg=True)
    if not ok:
        return None, jobs, error
    return candidate, jobs, ""


def _host_slug(url: str) -> str:
    from urllib.parse import urlsplit

    host = urlsplit(str(url or "")).hostname or ""
    return host.split(".")[0].replace("-", " ").title()


def _candidate_payload(candidate: Candidate, jobs: int) -> dict[str, Any]:
    return {
        "company": candidate.company,
        "adapter": candidate.adapter,
        "board": candidate.board,
        "url": candidate.source_url,
        "jobs": jobs,
    }


def search_probe(
    company: str = "",
    url: str = "",
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    config = _config(config)
    company = str(company or "").strip()
    url = str(url or "").strip()
    if not company and not url:
        return {"ok": False, "error": "company or url is required"}
    if company and _is_agency(company):
        return {"ok": False, "error": "staffing/recruitment agencies are not employers"}
    try:
        candidate, jobs, error = _resolve(company=company, url=url, config=config)
    except Exception as exc:  # noqa: BLE001 - tool output, not a crash
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]}
    if candidate is None:
        return {"ok": False, "error": (error or "not a usable board")[:500]}
    return {"ok": True, "candidate": _candidate_payload(candidate, jobs)}


def search_resolve(
    lead_key: str,
    register: bool = False,
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    config = _config(config)
    key = str(lead_key or "").strip()
    if not key:
        return {"ok": False, "error": "lead_key is required"}
    conn = _scan_conn(config)
    try:
        row = conn.execute("SELECT * FROM leads WHERE lead_key=?", (key,)).fetchone()
        if row is None:
            return {"ok": False, "error": "lead not found"}
        lead = dict(row)
        candidate, jobs, error = _resolve(
            company=str(lead.get("company") or ""),
            url=str(lead.get("url") or ""),
            config=config,
        )
        if candidate is None:
            conn.execute(
                "UPDATE leads SET status='unresolved', last_seen_at=? WHERE lead_key=?",
                (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), key),
            )
            conn.commit()
            return {"ok": False, "error": (error or "unresolved")[:500]}
        registered = False
        if register:
            _register_candidate(
                conn,
                candidate,
                channel="agent",
                query=f"lead:{key}",
                now=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                apply=True,
            )
            conn.execute(
                """UPDATE leads SET status='promoted', board_source=?, board=?,
                   last_seen_at=? WHERE lead_key=?""",
                (
                    candidate.adapter,
                    candidate.board,
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    key,
                ),
            )
            conn.commit()
            registered = True
        return {
            "ok": True,
            "candidate": _candidate_payload(candidate, jobs),
            "registered": registered,
        }
    finally:
        conn.close()


def search_register(
    url: str,
    company: str = "",
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    """Register an employer board only after a fresh validation pass."""
    config = _config(config)
    if not str(url or "").strip():
        return {"ok": False, "error": "url is required"}
    probe = search_probe(company=company, url=url, config=config)
    if not probe.get("ok"):
        return probe
    candidate_data = probe["candidate"]
    candidate = Candidate(
        adapter=str(candidate_data["adapter"]),
        board=str(candidate_data["board"]),
        company=str(candidate_data["company"]),
        source_url=str(candidate_data["url"]),
        query="agent:register",
    )
    conn = _scan_conn(config)
    try:
        _register_candidate(
            conn,
            candidate,
            channel="agent",
            query="agent:register",
            now=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            apply=True,
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "registered": _candidate_payload(candidate, int(candidate_data["jobs"]))}


def search_postings(
    query: str = "",
    limit: int = 20,
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    config = _config(config)
    text = str(query or "").strip()
    params: list[Any] = []
    where = ["closed_at IS NULL"]
    if text:
        where.append("(lower(title) LIKE ? OR lower(company) LIKE ?)")
        needle = f"%{text.casefold()}%"
        params.extend([needle, needle])
    try:
        conn = _scan_conn(config)
        try:
            rows = conn.execute(
                f"""SELECT key, company, title, location, url, source, eligible,
                           entry_confidence, first_seen_at, last_seen_at
                    FROM postings WHERE {' AND '.join(where)}
                    ORDER BY eligible DESC, last_seen_at DESC LIMIT ?""",
                (*params, max(1, min(int(limit), 100))),
            ).fetchall()
        finally:
            conn.close()
        return {"postings": [dict(row) for row in rows], "count": len(rows)}
    except sqlite3.Error as error:
        return {"error": f"postings are not readable: {error}", "postings": []}


def application_get(application_id: int, config: AgentConfig | None = None) -> dict[str, Any]:
    config = _config(config)
    job = apply_queue.get_job(_scoped_application_id(application_id), db_path=str(config.apply_db))
    if job is None:
        return {"ok": False, "error": "application not found"}
    keys = (
        "id", "status", "company", "title", "location", "url", "apply_url",
        "ats", "strategy", "match_score", "readiness", "mode", "attempts",
        "last_error", "review_reason", "resume_path",
    )
    return {"ok": True, "application": {key: job.get(key) for key in keys}}


def form_dump(application_id: int, config: AgentConfig | None = None) -> dict[str, Any]:
    config = _config(config)
    job = apply_queue.get_job(_scoped_application_id(application_id), db_path=str(config.apply_db))
    if job is None:
        return {"ok": False, "error": "application not found"}
    base = config.db_path.parent / "agent" / "tool-runs"
    base.mkdir(parents=True, exist_ok=True)
    run_dir = base / f"dump-{int(application_id)}-{uuid.uuid4().hex[:10]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        job_file = _write_job_file(run_dir, job)
        snapshot = apply_runner.run_dump(job_file, run_dir / "dump.json", timeout=100)
        return {
            "ok": True,
            "dump_path": str(run_dir / "dump.json"),
            "snapshot": _compact_snapshot(snapshot),
        }
    except Exception as error:  # noqa: BLE001 - the agent needs the failure text
        return {"ok": False, "error": f"{type(error).__name__}: {error}"[:800]}


def inferred_store_path(config: AgentConfig, application_id: int) -> Path:
    return config.db_path.parent / "agent" / "inferred" / f"app-{int(application_id)}.json"


def fetch_job_description(config: AgentConfig, job: dict[str, Any]) -> str:
    """Look up the posting's full job description from ``scan_db`` when available."""
    posting_key = str(job.get("posting_key") or job.get("source_job_id") or "").strip()
    url = str(job.get("url") or "").strip()
    if not posting_key and not url:
        return ""
    if not config.scan_db.is_file():
        return ""
    try:
        conn = sqlite3.connect(str(config.scan_db))
        conn.row_factory = sqlite3.Row
        try:
            row = None
            if posting_key:
                row = conn.execute(
                    "SELECT description FROM postings WHERE key=? LIMIT 1",
                    (posting_key,),
                ).fetchone()
            if row is None and url:
                row = conn.execute(
                    "SELECT description FROM postings WHERE url=? LIMIT 1",
                    (url,),
                ).fetchone()
            return str((row["description"] if row else "") or "").strip()
        finally:
            conn.close()
    except sqlite3.Error:
        return ""


def resume_build(
    application_id: int,
    *,
    jd_text: str = "",
    focus_keywords: list[str] | None = None,
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    """Build a verified 1-page ATS keyword-tailored PDF resume for one application."""
    from ..apply.resume_builder import ResumeBuildError, build_tailored_resume

    config = _config(config)
    application_id = _scoped_application_id(application_id)
    if not config.resume_builder.enabled:
        return {"ok": False, "error": "resume_builder is disabled in config/agent.json"}
    job = apply_queue.get_job(application_id, db_path=str(config.apply_db))
    if job is None:
        return {"ok": False, "error": "application not found"}
    try:
        profile = Profile.load(config.profile, config.policy)
    except ProfileError as error:
        return {"ok": False, "error": str(error)}

    db_desc = fetch_job_description(config, job)
    combined_desc = "\n\n".join(part for part in (str(jd_text or "").strip(), db_desc) if part)
    try:
        result = build_tailored_resume(
            title=str(job.get("title") or ""),
            company=str(job.get("company") or ""),
            description=combined_desc,
            focus_keywords=focus_keywords,
            application_id=application_id,
            profile=profile,
            bank_path=config.resume_builder.bank_path,
            output_dir=config.resume_builder.output_dir,
            pdflatex_bin=config.resume_builder.pdflatex_bin,
            compile_pdf=True,
        )
    except ResumeBuildError as error:
        return {"ok": False, "error": str(error)[:800]}

    try:
        apply_queue.set_resume_path(
            application_id, str(result.pdf_path), db_path=str(config.apply_db)
        )
    except ValueError:
        pass

    return {
        "ok": True,
        "application_id": application_id,
        "value_from": "computed.tailored_resume_pdf",
        "approved_by_policy": profile.is_approved_upload(result.pdf_path),
        **result.as_dict(),
    }


def infer_answers_tool(
    application_id: int,
    questions: list[dict[str, Any]],
    *,
    jd_text: str = "",
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    """Infer answers for vague/compound form questions and persist local bindings."""
    from ..apply.inference import infer_form_answers, save_inferred_store

    config = _config(config)
    application_id = _scoped_application_id(application_id)
    job = apply_queue.get_job(application_id, db_path=str(config.apply_db))
    if job is None:
        return {"ok": False, "error": "application not found"}
    try:
        profile = Profile.load(config.profile, config.policy)
    except ProfileError as error:
        return {"ok": False, "error": str(error)}

    db_desc = fetch_job_description(config, job)
    combined_desc = "\n\n".join(part for part in (str(jd_text or "").strip(), db_desc) if part)
    tailored_path = str(job.get("resume_path") or "").strip() or None
    report = infer_form_answers(
        questions,
        profile,
        job=job,
        description=combined_desc,
        tailored_resume_path=tailored_path,
    )
    save_inferred_store(inferred_store_path(config, application_id), report, merge=True)
    return {
        "ok": True,
        "application_id": application_id,
        **report.redacted_payload(),
    }


def plan_validate(
    application_id: int,
    plan: dict[str, Any] | str,
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    from ..apply.inference import load_inferred_values

    config = _config(config)
    application_id = _scoped_application_id(application_id)
    if isinstance(plan, str):
        # Some models and bridges serialise the plan argument to a string; the
        # first live review turn hit exactly this and could not self-validate.
        try:
            plan = json.loads(plan)
        except ValueError:
            return {"ok": False, "error": "plan argument is not valid JSON"}
    if not isinstance(plan, dict):
        return {"ok": False, "error": "plan must be a JSON object"}
    try:
        profile = Profile.load(config.profile, config.policy)
        job = apply_queue.get_job(application_id, db_path=str(config.apply_db)) or {}
        inferred_values = load_inferred_values(inferred_store_path(config, application_id))
        description = fetch_job_description(config, job) if job else ""
        resolved = resolve_plan_values(
            plan,
            profile,
            profile.policy,
            job=job,
            description=description,
            inferred_values=inferred_values,
            tailored_resume_path=job.get("resume_path"),
        )
        base = config.db_path.parent / "agent" / "tool-runs"
        outdir = base / f"validate-{int(application_id)}-{uuid.uuid4().hex[:8]}"
        outdir.mkdir(parents=True, exist_ok=True)
        apply_runner.validate_plan(resolved, outdir, submit=False)
        return {"ok": True, "actions": len(resolved.get("actions") or [])}
    except Exception as error:  # noqa: BLE001 - validation is advisory to the agent
        return {"ok": False, "error": f"{type(error).__name__}: {error}"[:800]}


def profile_catalog_tool(config: AgentConfig | None = None) -> dict[str, Any]:
    config = _config(config)
    try:
        profile = Profile.load(config.profile, config.policy)
        return {"ok": True, **profile_catalog(profile, profile.policy)}
    except ProfileError as error:
        return {"ok": False, "error": str(error)}


def application_mark(
    application_id: int,
    status: str,
    reason: str,
    config: AgentConfig | None = None,
) -> dict[str, Any]:
    config = _config(config)
    if status not in {"needs_review", "blocked"}:
        return {"ok": False, "error": "only needs_review or blocked may be set by an agent"}
    if not str(reason or "").strip():
        return {"ok": False, "error": "reason is required"}
    application_id = _scoped_application_id(application_id)
    job = apply_queue.claim_job(int(application_id), db_path=str(config.apply_db))
    if job is None:
        return {"ok": False, "error": "application is not claimable"}
    token = str(job.get("claim_token") or "")
    if status == "blocked":
        apply_queue.mark_blocked(
            int(application_id), token, str(reason)[:500], db_path=str(config.apply_db)
        )
    else:
        apply_queue.mark_needs_review(
            int(application_id), token, str(reason)[:500], db_path=str(config.apply_db)
        )
    return {"ok": True, "status": status}


def policy_summary(config: AgentConfig | None = None) -> dict[str, Any]:
    config = _config(config)
    try:
        profile = Profile.load(config.profile, config.policy)
    except ProfileError as error:
        return {"ok": False, "error": str(error)}
    policy = profile.policy
    return {
        "ok": True,
        "full_auto_submit": bool(policy.get("full_auto_submit")),
        "allow_tailored_resumes": bool(policy.get("allow_tailored_resumes")),
        "verification_code_access_confirmed": bool(policy.get("verification_code_access_confirmed")),
        "account_creation_confirmed": bool(policy.get("account_creation_confirmed")),
        "work_authorization": policy.get("work_authorization"),
        "salary_expectations": policy.get("salary_expectations"),
        "optional_self_identification": policy.get("optional_self_identification"),
        "approved_upload_basenames": [
            Path(str(item)).name for item in policy.get("approved_uploads") or []
        ],
    }
