"""Agentic application preparation with a deterministic commit boundary.

The model may inspect a portal and propose a plan.  It never receives the
candidate's PII values and never submits.  Values are referenced as
``value_from: profile.<path>`` and resolved locally; the existing Playwright
engine and the existing queue state machine perform and record the submission.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from ...apply import queue as apply_queue
from ...apply import runner as apply_runner
from ...apply.portals import default_registry
from ...apply.profile import Profile, ProfileError
from .. import ledger
from ..opencode import OpenCodeRun, extract_json_object
from .base import Prepared, TaskContext, compose_prompt, load_prompt, profile_catalog


class PlanError(ValueError):
    """The model produced a plan that cannot be made safe."""


class ApplyHandler:
    kind = "apply"

    def prepare(self, ctx: TaskContext) -> Prepared:
        config = ctx.config
        job_id = int(ctx.payload.get("application_id") or 0)
        if not job_id:
            return Prepared(prompt="", agent=config.apply_agent, skip_result={"reason": "no application_id"})
        if not config.apply.enabled:
            return Prepared(
                prompt="",
                agent=config.apply_agent,
                skip_result={"reason": "apply agent is disabled in config/agent.json"},
            )
        job = apply_queue.get_job(job_id, db_path=str(config.apply_db))
        if job is None:
            return Prepared(prompt="", agent=config.apply_agent, skip_result={"reason": "application not found"})
        if job["status"] not in {"pending", "retry"}:
            return Prepared(
                prompt="",
                agent=config.apply_agent,
                skip_result={"reason": f"application status is {job['status']}"},
            )
        try:
            profile = Profile.load(config.profile, config.policy)
        except ProfileError as error:
            raise PlanError(f"profile is not usable: {error}") from error

        job_file = _write_job_file(ctx.run_dir, job)
        snapshot: dict[str, Any] | None = None
        snapshot_error = ""
        if config.apply.predump:
            try:
                snapshot = apply_runner.run_dump(
                    job_file, ctx.run_dir / "dump.json", timeout=100
                )
            except Exception as error:  # noqa: BLE001 - a failed predump is context, not a task failure
                snapshot_error = str(error)[:300]

        portal = default_registry().match(str(job.get("url") or ""), str(job.get("ats") or ""))
        compact = {
            "application_id": job["id"],
            "company": job.get("company"),
            "title": job.get("title"),
            "location": job.get("location"),
            "url": job.get("url"),
            "apply_url": job.get("apply_url"),
            "ats": job.get("ats"),
            "strategy": job.get("strategy"),
            "match_score": job.get("match_score"),
            "portal": {
                "name": portal.name,
                "family": portal.family,
                "strategy": portal.strategy,
                "requires_account": portal.requires_account,
                "iframe": portal.iframe,
                "submit_labels": list(portal.submit_labels),
                "confirmation_text": list(portal.confirmation_text),
            },
        }
        policy = profile.policy
        task_input = {
            "job": compact,
            "step_index": int(ctx.payload.get("step_index") or 0),
            "mode": config.apply.mode,
            "submit_allowed": bool(config.apply.submit),
            "policy": {
                "full_auto_submit": bool(policy.get("full_auto_submit")),
                "work_authorization": policy.get("work_authorization"),
                "salary_expectations": policy.get("salary_expectations"),
                "optional_self_identification": policy.get("optional_self_identification"),
                "approved_upload_basenames": [
                    Path(str(item)).name for item in policy.get("approved_uploads") or []
                ],
            },
            "profile_catalog": profile_catalog(profile, policy),
            "form_snapshot": _compact_snapshot(snapshot),
            "form_snapshot_error": snapshot_error,
            "tool_contract": {
                "jobscan_application_get": "re-read the queue row",
                "jobscan_form_dump": "run the deterministic form inspector",
                "jobscan_plan_validate": "validate a candidate plan without submitting",
                "jobscan_profile_catalog": "list value_from paths (no values)",
                "jobscan_application_mark": "mark needs_review/blocked, never submit",
            },
            "output_schema": {
                "plan": {"actions": ["same action vocabulary as the engine"]},
                "answers": [{"label": "form label", "value_from": "profile.identity.first_name"}],
                "steps": [
                    {
                        "step_index": "current step number",
                        "page_digest": "sha256 of URL + stable heading after the transition",
                        "status": "seen",
                    }
                ],
                "more_steps": "true when the portal continues past the last planned step",
                "needs_human": "empty when autonomous; a concrete reason otherwise",
                "notes": "short operational note",
            },
        }
        prompt = compose_prompt(
            load_prompt("apply"),
            task_input,
            max_chars=config.max_prompt_chars,
        )
        ctx.log(
            "apply.prepare",
            {
                "application_id": job_id,
                "portal": portal.name,
                "fields": len((snapshot or {}).get("fields") or []),
            },
        )
        return Prepared(
            prompt=prompt,
            agent=config.apply_agent,
            session_id=ctx.task.get("session_id") or "",
        )

    def apply(self, ctx: TaskContext, run: OpenCodeRun) -> dict[str, Any]:
        if not run.ok:
            raise RuntimeError(f"apply agent failed: {run.error or 'unknown error'}")
        payload = extract_json_object(
            run.final_text or run.text,
            preferred_keys=("plan", "needs_human", "answers"),
        )
        if payload is None:
            return self._mark_review(ctx, "agent returned no parseable plan", {})

        if payload.get("answers"):
            answers_path = ctx.write_json("answers.json", payload.get("answers"))
            ctx.artifact(answers_path, "answers")
        needs_human = str(payload.get("needs_human") or "").strip()
        steps = payload.get("steps")
        if isinstance(steps, list) and steps:
            steps_path = ctx.write_json("steps.json", steps)
            ctx.artifact(steps_path, "steps")
        plan = payload.get("plan")
        if isinstance(plan, list):
            plan = {"actions": plan}
        if needs_human:
            return self._mark_review(ctx, needs_human, payload)

        if not isinstance(plan, dict) or not isinstance(plan.get("actions"), list):
            return self._mark_review(ctx, "agent returned a plan without an actions list", payload)

        try:
            profile = Profile.load(ctx.config.profile, ctx.config.policy)
        except ProfileError as error:
            raise PlanError(f"profile is not usable: {error}") from error
        try:
            resolved = resolve_plan_values(plan, profile, profile.policy)
        except PlanError as error:
            return self._mark_review(ctx, f"plan references an unavailable value: {error}", payload)
        original_path = ctx.write_json("plan.original.json", plan)
        resolved_path = ctx.write_json("plan.resolved.json", resolved)
        ctx.artifact(original_path, "plan_original")
        ctx.artifact(resolved_path, "plan_resolved")

        outdir = ctx.run_dir / "engine"
        outdir.mkdir(parents=True, exist_ok=True)
        submit = bool(ctx.config.apply.submit and ctx.config.apply.mode == "auto")
        # The model never gets to author the irreversible click.  Strip any
        # submit-shaped click it proposed, then append exactly one deterministic
        # submit control in auto mode.
        resolved = _without_submit_actions(resolved)
        if submit:
            job_id = int(ctx.payload.get("application_id") or 0)
            job_hint = apply_queue.get_job(job_id, db_path=str(ctx.config.apply_db))
            portal = default_registry().match(
                str((job_hint or {}).get("url") or ""),
                str((job_hint or {}).get("ats") or ""),
            )
            if any(
                step.get("action") in {"create_account", "verify_code"}
                for step in resolved.get("actions") or []
            ):
                return self._mark_review(
                    ctx,
                    "auto mode refused an account/code action; review required",
                    payload,
                )
            resolved = _append_submit(resolved, portal)
        final_path = ctx.write_json("plan.final.json", resolved)
        ctx.artifact(final_path, "plan_final")
        try:
            apply_runner.validate_plan(resolved, outdir, submit=submit)
        except ValueError as error:
            return self._mark_review(
                ctx, f"plan failed deterministic validation: {error}", payload
            )

        if not submit:
            return self._mark_review(
                ctx,
                "agent plan prepared for review",
                payload,
                extra={
                    "plan_path": str(final_path),
                    "step_index": int(ctx.payload.get("step_index") or 0),
                    "more_steps": bool(payload.get("more_steps")),
                },
            )

        if ctx.lease_token and not ledger.heartbeat(
            ctx.conn, ctx.task_id, ctx.lease_token, lease_seconds=ctx.config.lease_seconds
        ):
            return {"status": "lease_lost", "reason": "task lease expired before submission"}

        job_id = int(ctx.payload.get("application_id") or 0)
        result = claim_and_execute_submission(
            config=ctx.config,
            job_id=job_id,
            plan=resolved,
            timeout=min(900, ctx.config.timeout_seconds),
            log=ctx.log,
        )
        if isinstance(result.get("evidence"), dict):
            evidence_path = ctx.write_json("confirmation.json", result["evidence"])
            ctx.artifact(evidence_path, "confirmation")
        return result



    def _mark_review(
        self,
        ctx: TaskContext,
        reason: str,
        payload: dict[str, Any],
        *,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if ctx.lease_token and not ledger.heartbeat(
            ctx.conn, ctx.task_id, ctx.lease_token, lease_seconds=ctx.config.lease_seconds
        ):
            return {"status": "lease_lost", "reason": "task lease expired before submission"}

        job_id = int(ctx.payload.get("application_id") or 0)
        job = apply_queue.claim_job(job_id, db_path=str(ctx.config.apply_db))
        if job is None:
            return {"status": "skipped", "reason": "application is no longer claimable"}
        token = str(job.get("claim_token") or "")
        apply_queue.mark_needs_review(
            job_id, token, reason[:500], db_path=str(ctx.config.apply_db)
        )
        ctx.log("apply.needs_review", {"application_id": job_id, "reason": reason[:300]})
        return {
            "status": "needs_review",
            "application_id": job_id,
            "reason": reason[:500],
            **(extra or {}),
        }


def claim_and_execute_submission(
    *,
    config: Any,
    job_id: int,
    plan: dict[str, Any],
    timeout: int = 900,
    log: Any = None,
) -> dict[str, Any]:
    """Claim the queued row and execute the deterministic submit path.

    Shared by the auto handler and the operator ``approve-plan`` command so the
    two can never drift.  ``plan`` must be value-resolved, stripped of submit
    actions, and end with exactly the one deterministic submit click + textdump
    that the caller appended; ``validate_plan(submit=True)`` must already have
    passed.  Every queue write is fenced by the claim token.  A failure before
    the boundary leaves the row claimable; a failure after it sets
    ``needs_review`` with the receipt-repair hint - never an automatic retry.
    """
    job = apply_queue.claim_job(job_id, db_path=str(config.apply_db))
    if job is None:
        return {"status": "skipped", "reason": "application is no longer claimable"}
    token = str(job.get("claim_token") or "")
    boundary_crossed = False
    engine_dir = Path(tempfile.mkdtemp(prefix="sg-grad-scanner-agent-"))
    try:
        engine_job = _write_job_file(engine_dir, job)
        engine_plan = engine_dir / "plan.json"
        engine_plan.write_text(json.dumps(plan, indent=2, sort_keys=True), encoding="utf-8")
        # A plan that passed syntax validation still has to survive the
        # origin, upload, email, sponsorship and required-field checks.
        apply_runner._deterministic_preflight(engine_job, plan)
        authorization = engine_dir / "authorization.json"
        apply_queue.write_submission_authorization(
            job_id, token, authorization, db_path=str(config.apply_db)
        )
        boundary_crossed = True
        output = apply_runner.run_fill(
            engine_job,
            engine_plan,
            engine_dir,
            submit=True,
            timeout=timeout,
            authorization=str(authorization),
        )
        output_path = engine_dir / "engine-output.jsonl"
        output_path.write_text(output, encoding="utf-8")
        evidence = apply_runner.build_confirmation_evidence(engine_job, output_path)
        apply_queue.mark_submitted(job_id, token, evidence, db_path=str(config.apply_db))
        if log:
            log("apply.submitted", {"application_id": job_id})
        return {
            "status": "submitted",
            "application_id": job_id,
            "confirmation": evidence.get("confirmation_text", "")[:300],
            "evidence": evidence,
            "engine_dir": str(engine_dir),
        }
    except Exception as error:  # noqa: BLE001 - the durable boundary decides what is safe
        message = f"{type(error).__name__}: {error}"[:1500]
        prefix = "submit outcome uncertain" if boundary_crossed else "submission blocked"
        try:
            apply_queue.mark_needs_review(
                job_id, token, f"{prefix}: {message}",
                db_path=str(config.apply_db),
            )
        except ValueError:
            pass
        if log:
            log("apply.submit_uncertain", {"application_id": job_id, "error": message})
        return {
            "status": "needs_review",
            "application_id": job_id,
            "reason": f"{prefix}: {message}",
            "repair": (
                "verify the receipt in the run dir; if the application was filed, "
                "complete it with `python3 -m jobscan.agent verify-receipt "
                f"{job_id} --evidence <confirmation.json>` instead of requeueing"
            ),
        }

def _without_submit_actions(plan: dict[str, Any]) -> dict[str, Any]:
    """Drop the model's final submit click but keep navigation clicks.

    A portal often needs an early "Apply" click to open the form.  That click
    matches the same vocabulary as a submit control, so only a trailing click
    that follows real field work is removed.  Any click explicitly labelled
    "Submit" or "Send application" is always removed.
    """
    actions = plan.get("actions")
    if not isinstance(actions, list):
        return plan
    field_actions = {"fill", "type", "select", "check", "upload", "pick_option"}
    last_click = max(
        (index for index, step in enumerate(actions) if isinstance(step, dict) and step.get("action") == "click"),
        default=-1,
    )
    has_fields_before = False
    kept: list[Any] = []
    for index, step in enumerate(actions):
        if not isinstance(step, dict):
            kept.append(step)
            continue
        target = str(step.get("target") or "")
        is_click = step.get("action") == "click" and target.startswith("@button|")
        label = target[8:] if is_click else ""
        if is_click and re.search(r"\b(submit|send application)\b", label, re.IGNORECASE):
            continue
        if (
            is_click
            and index == last_click
            and has_fields_before
            and apply_runner.SUBMIT_LABEL.search(label)
        ):
            continue
        kept.append(step)
        if step.get("action") in field_actions:
            has_fields_before = True
    return {**plan, "actions": kept}


def _append_submit(plan: dict[str, Any], portal: Any) -> dict[str, Any]:
    actions = list(plan.get("actions") or [])
    label = next(
        (str(item).strip() for item in getattr(portal, "submit_labels", ()) if str(item).strip()),
        "Submit application",
    )
    target = f"@button|{label}"
    if not re.fullmatch(r"@button\|[A-Za-z0-9 /'&,:.-]{2,120}", target):
        target = "@button|Submit application"
    # The deterministic click owns the boundary: whatever the plan carries
    # AFTER its last field action is by intent a post-click step (a code-gate
    # verify_code, a gate-inspection dump, the receipt textdump), and the
    # code email only arrives after the click - so the click is INSERTED
    # after the last field action, before those steps. A plan with nothing
    # after its field work gets the click plus the receipt textdump
    # appended, exactly as before.
    field_actions = {"fill", "type", "select", "check", "upload", "pick_option"}
    insert_at = next(
        (
            index for index in range(len(actions) - 1, -1, -1)
            if isinstance(actions[index], dict) and actions[index].get("action") in field_actions
        ),
        None,
    )
    if insert_at is not None and insert_at + 1 < len(actions):
        actions.insert(insert_at + 1, {"action": "click", "target": target})
        return {**plan, "actions": actions}
    actions.append({"action": "click", "target": target})
    actions.append({"action": "textdump"})
    return {**plan, "actions": actions}


def _write_job_file(directory: Path, job: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "job.json"
    target.write_text(
        json.dumps(
            {
                "url": job.get("url"),
                "apply_url": job.get("apply_url"),
                "source_job_id": job.get("source_job_id") or job.get("posting_key"),
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return target


def _compact_snapshot(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(snapshot, dict):
        return None
    fields = []
    for field in (snapshot.get("fields") or [])[:80]:
        if not isinstance(field, dict):
            continue
        fields.append(
            {
                "label": str(field.get("label") or "")[:160],
                "type": str(field.get("type") or "")[:40],
                "required": bool(field.get("req")),
                "options": [str(item)[:80] for item in (field.get("options") or [])[:20]],
            }
        )
    return {
        "url": str(snapshot.get("url") or ""),
        "title": str(snapshot.get("title") or ""),
        "fields": fields,
        "portal_fingerprints": snapshot.get("portal_fingerprints") or [],
        "buttons": [str(item)[:80] for item in (snapshot.get("buttons") or [])[:20]],
    }


def resolve_plan_values(
    plan: dict[str, Any], profile: Profile, policy: dict[str, Any]
) -> dict[str, Any]:
    """Resolve ``value_from`` references locally, before validation.

    The model never sees the profile values.  A missing or disallowed path is
    a plan error, not a blank field, so an unanswerable question is surfaced
    rather than guessed.
    """
    resolved = copy.deepcopy(plan)
    actions = resolved.get("actions")
    if not isinstance(actions, list):
        raise PlanError("plan.actions must be a list")
    for index, step in enumerate(actions):
        if not isinstance(step, dict):
            raise PlanError(f"action {index} is not an object")
        reference = step.pop("value_from", None)
        if reference is None:
            continue
        if "value" in step:
            raise PlanError(f"action {index} has both value and value_from")
        step["value"] = resolve_profile_path(str(reference), profile, policy)
    return resolved


def resolve_profile_path(reference: str, profile: Profile, policy: dict[str, Any]) -> Any:
    text = str(reference or "").strip()
    if not text:
        raise PlanError("empty value_from reference")
    if text.startswith("profile."):
        value = profile.get(text[len("profile.") :])
    elif text.startswith("policy."):
        value = profile.policy_get(text[len("policy.") :])
    elif text.startswith("computed."):
        value = _computed(text[len("computed.") :], profile, policy)
    else:
        raise PlanError(f"unsupported value_from namespace: {text}")
    if value is None or value == "":
        raise PlanError(f"value_from path is empty: {text}")
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def _split_month_year(value: Any) -> tuple[str, str]:
    """Split a combined month/year value into (month name, year).

    Accepts ``MM/YYYY``, ``MM-YYYY``, ``YYYY-MM`` and ``Month YYYY`` - the
    form the profile stores or a portal might display.  Portals that want
    month names (a Greenhouse start-date select, for example) get them from
    the same source string.  Anything unparsable is a plan error: a date is
    never guessed.
    """
    text = str(value or "").strip()
    match = re.fullmatch(r"(\d{1,2})\s*[/.\-]\s*(\d{4})", text)
    if match:
        month, year = int(match.group(1)), match.group(2)
    else:
        reverse = re.fullmatch(r"(\d{4})\s*[-/]\s*(\d{1,2})", text)
        if reverse:
            month, year = int(reverse.group(2)), reverse.group(1)
        else:
            named = re.fullmatch(r"([A-Za-z]+)\s*,?\s*(\d{4})", text)
            if named:
                month_name = named.group(1).strip().capitalize()
                if month_name not in _MONTHS:
                    raise PlanError(f"unknown month name in date value: {text}")
                return month_name, named.group(2)
            raise PlanError(f"date value is not month/year: {text}")
    if not 1 <= month <= 12:
        raise PlanError(f"month out of range in date value: {text}")
    return _MONTHS[month - 1], year


def _computed(name: str, profile: Profile, policy: dict[str, Any]) -> Any:
    date_sources = {
        "start_month": "education.start_month_year",
        "start_year": "education.start_month_year",
        "grad_month": "education.grad_month_year",
        "grad_year": "education.grad_month_year",
    }
    if name in date_sources:
        month, year = _split_month_year(profile.get(date_sources[name]))
        return month if name.endswith("month") else year
    mapping = {
        "full_name": profile.get("identity.legal_name"),
        "first_name": profile.get("identity.first_name"),
        "last_name": profile.get("identity.last_name"),
        "email": profile.get("contact.email"),
        "phone_digits": profile.get("contact.phone_digits_only"),
        "city": profile.get("address.city"),
        "country": profile.get("address.country"),
        "linkedin": profile.get("contact.linkedin_url"),
        "github": profile.get("contact.github_url"),
        "application_email": policy.get("application_email"),
    }
    if name not in mapping:
        raise PlanError(f"unknown computed value: {name}")
    return mapping[name]


def cleanup_temp(path: str | Path) -> None:
    """Best-effort removal of an engine temp dir (kept on failure for audit)."""
    target = Path(path)
    if target.is_dir() and target.name.startswith("sg-grad-scanner-agent-"):
        shutil.rmtree(target, ignore_errors=True)
