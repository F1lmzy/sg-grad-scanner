"""Operator-side execution of a reviewed plan (assisted mode).

``python3 -m jobscan.agent approve-plan <id>`` fills the form with the exact
reviewed plan and stops - a preview with per-step screenshots, no filing, no
queue mutation.  ``--submit`` supersedes the review hold on that one row and
files the application through the same deterministic gates the auto handler
uses: claim token, submission authorization, preflight, a single submit click
appended by this code (never by the plan), same-origin confirmation text plus a
hash-verified screenshot.  A crash after the boundary keeps the existing
semantics: the row lands in ``needs_review``, never an automatic retry.

The reviewed plan is stripped of any submit-shaped action on load, so even a
hand-edited plan cannot smuggle a filing click past the operator.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from ..apply import queue as apply_queue
from ..apply import runner as apply_runner
from ..apply.portals import default_registry
from ..apply.profile import Profile, ProfileError
from . import ledger
from .config import AgentConfig
from .handlers.apply import (
    _append_submit,
    _without_submit_actions,
    _write_job_file,
    claim_and_execute_submission,
)


def find_latest_plan(config: AgentConfig, application_id: int) -> str | None:
    """The newest ledger apply task's reviewed plan for this application."""
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        for task in ledger.list_tasks(conn, kind="apply", limit=100):
            payload = task.get("payload") or {}
            if int(payload.get("application_id") or 0) != int(application_id):
                continue
            result = task.get("result") or {}
            path = str(result.get("plan_path") or "")
            if path and Path(path).is_file():
                return path
    finally:
        conn.close()
    return None


def _audit(config: AgentConfig, data: dict[str, Any], artifact: Path) -> None:
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    try:
        ledger.log_event(conn, "operator.approve_plan", data)
        ledger.add_artifact(conn, artifact, "approved_plan")
    finally:
        conn.close()


def execute_approved_plan(
    config: AgentConfig,
    application_id: int,
    *,
    plan_path: str | None = None,
    submit: bool = False,
) -> dict[str, Any]:
    application_id = int(application_id)
    if not config.apply.enabled:
        return {"ok": False, "error": "apply agent is disabled in config/agent.json"}
    job = apply_queue.get_job(application_id, db_path=str(config.apply_db))
    if job is None:
        return {"ok": False, "error": f"application {application_id} not found"}

    selected = Path(plan_path).expanduser() if plan_path else None
    if selected is None:
        found = find_latest_plan(config, application_id)
        if not found:
            return {
                "ok": False,
                "error": (
                    "no reviewed plan found for this application; "
                    "run a review turn first or pass --plan PATH"
                ),
            }
        selected = Path(found)
    if not selected.is_file():
        return {"ok": False, "error": f"plan file not found: {selected}"}
    plan_digest = hashlib.sha256(selected.read_bytes()).hexdigest()
    try:
        plan = json.loads(selected.read_text(encoding="utf-8"))
    except ValueError as error:
        return {"ok": False, "error": f"plan file is not valid JSON: {error}"}
    if not isinstance(plan, dict) or not isinstance(plan.get("actions"), list):
        return {"ok": False, "error": "plan file must contain an actions list"}

    # Whatever the plan says, this code owns the submit click.
    resolved = _without_submit_actions(plan)

    outdir = (
        config.db_path.parent
        / "agent"
        / "approvals"
        / f"apply-{application_id}-{time.strftime('%Y%m%dT%H%M%SZ')}"
    )
    outdir.mkdir(parents=True, exist_ok=True)

    if not submit:
        try:
            apply_runner.validate_plan(resolved, outdir, submit=False)
        except ValueError as error:
            return {"ok": False, "error": f"approved plan failed validation: {error}"}
        (outdir / "plan.approved.json").write_text(
            json.dumps(resolved, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        job_file = _write_job_file(outdir, job)
        output = apply_runner.run_fill(
            job_file,
            outdir / "plan.approved.json",
            outdir,
            submit=False,
            timeout=min(900, config.timeout_seconds),
        )
        output_path = outdir / "engine-output.jsonl"
        output_path.write_text(output, encoding="utf-8")
        _audit(
            config,
            {
                "application_id": application_id,
                "plan_path": str(selected),
                "plan_sha256": plan_digest,
                "submit": False,
                "result": "filled_preview",
            },
            outdir / "plan.approved.json",
        )
        return {
            "ok": True,
            "status": "filled_preview",
            "application_id": application_id,
            "plan_sha256": plan_digest,
            "outdir": str(outdir),
            "note": (
                "form filled and screenshotted, nothing submitted; the queue row "
                "is unchanged. Re-run with --submit to file through the full gates."
            ),
        }

    # --submit: the operator's explicit invocation is the authorisation, but
    # the policy must still allow full-auto submission.
    try:
        policy = Profile.load(config.profile, config.policy).policy
    except ProfileError as error:
        return {"ok": False, "error": f"profile is not usable: {error}"}
    if not policy.get("full_auto_submit"):
        return {"ok": False, "error": "full_auto_submit is false in application_policy.json"}

    portal = default_registry().match(str(job.get("url") or ""), str(job.get("ats") or ""))
    resolved = _append_submit(resolved, portal)
    try:
        apply_runner.validate_plan(resolved, outdir, submit=True)
    except ValueError as error:
        return {"ok": False, "error": f"approved plan failed validation: {error}"}
    (outdir / "plan.approved.json").write_text(
        json.dumps(resolved, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    if str(job.get("status")) == "needs_review":
        if job.get("submission_started_at"):
            return {
                "ok": False,
                "error": (
                    "this row crossed the submission boundary before; verify the "
                    "receipt (`python3 -m jobscan.agent verify-receipt "
                    f"{application_id} --evidence <confirmation.json>`) instead of "
                    "submitting again"
                ),
            }
        # The operator approval supersedes the review hold on this row only.
        apply_queue.requeue_review(application_id, db_path=str(config.apply_db))

    # The claim attempt cap exists so the AUTO worker stops and defers to a
    # human.  This explicit operator submission IS that human decision, so a
    # row that merely exhausted its claim budget gets a fresh one under audit.
    # A row that crossed the submission boundary never reaches this point: it
    # is refused above with a verify-receipt instruction.
    budget_reset = False
    if (
        int(job.get("attempts") or 0) >= apply_queue.MAX_ATTEMPTS
        and str(job.get("status")) in ("pending", "retry")
    ):
        apply_queue.reset_attempt_budget(
            application_id,
            reason="operator approve-plan submission",
            db_path=str(config.apply_db),
        )
        budget_reset = True

    result = claim_and_execute_submission(
        config=config,
        job_id=application_id,
        plan=resolved,
        timeout=min(900, config.timeout_seconds),
    )
    if isinstance(result.get("evidence"), dict):
        (outdir / "confirmation.json").write_text(
            json.dumps(result["evidence"], indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    _audit(
        config,
        {
            "application_id": application_id,
            "plan_path": str(selected),
            "plan_sha256": plan_digest,
            "submit": True,
            "attempt_budget_reset": budget_reset,
            "result": str(result.get("status")),
        },
        outdir / "plan.approved.json",
    )
    result["ok"] = result.get("status") == "submitted"
    result["plan_sha256"] = plan_digest
    result["outdir"] = str(outdir)
    return result
