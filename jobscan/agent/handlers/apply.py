"""Agentic application preparation and autonomous submission with deterministic gates.

The model inspects a portal, builds an ATS-tailored 1-page resume, infers
vague form questions from config, and proposes a plan.  It never receives the
candidate's raw PII values and never clicks Submit directly.  Values are
referenced as ``value_from: profile.<path> | policy.<path> | computed.<name> |
inferred.<key>`` and resolved locally; the deterministic Playwright engine and
queue state machine perform preflight, authorization, multi-step progression,
and receipt-verified submission.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterator

from ...apply import queue as apply_queue
from ...apply import runner as apply_runner
from ...apply.inference import (
    infer_form_answers,
    load_inferred_values,
    save_inferred_store,
    synthesize_about_me,
    synthesize_cover_letter,
    synthesize_why_company,
)
from ...apply.portals import default_registry
from ...apply.profile import Profile, ProfileError
from ...apply.resume_builder import ResumeBuildError, build_tailored_resume
from .. import ledger
from ..opencode import OpenCodeRun, extract_json_object
from .base import Prepared, TaskContext, compose_prompt, load_prompt, profile_catalog


class PlanError(ValueError):
    """The model produced a plan that cannot be made safe."""


@contextlib.contextmanager
def _with_storage_state(storage_state: str | Path | None) -> Iterator[None]:
    """Temporarily set ``JOBFORM_STORAGE`` for multi-step dump/fill calls."""
    if not storage_state:
        yield
        return
    path = Path(storage_state)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = os.environ.get("JOBFORM_STORAGE")
    os.environ["JOBFORM_STORAGE"] = str(path)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("JOBFORM_STORAGE", None)
        else:
            os.environ["JOBFORM_STORAGE"] = previous
        if path.is_file():
            try:
                path.chmod(0o600)
            except OSError:
                pass


def _session_path(config: Any, job_id: int) -> Path:
    base = config.db_path.parent / "agent" / "sessions"
    base.mkdir(parents=True, exist_ok=True)
    try:
        base.chmod(0o700)
    except OSError:
        pass
    return base / f"app-{int(job_id)}.json"


def _inferred_path(config: Any, job_id: int) -> Path:
    return config.db_path.parent / "agent" / "inferred" / f"app-{int(job_id)}.json"


def _snapshot_digest(snapshot: dict[str, Any] | None) -> str:
    if not isinstance(snapshot, dict):
        return ""
    labels = sorted(
        str(field.get("label") or field.get("name") or "").strip().casefold()
        for field in (snapshot.get("fields") or [])
        if isinstance(field, dict)
    )
    material = json.dumps(
        {
            "url": str(snapshot.get("url") or ""),
            "title": str(snapshot.get("title") or ""),
            "labels": labels,
            "snippet": str(snapshot.get("body_snippet") or "")[:400],
        },
        sort_keys=True,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _fetch_jd(config: Any, job: dict[str, Any]) -> str:
    from ..tools import fetch_job_description

    return fetch_job_description(config, job)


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

        step_index = int(ctx.payload.get("step_index") or 0)
        storage_state = str(ctx.payload.get("storage_state") or "").strip() or None
        description = _fetch_jd(config, job)

        # 1. ATS keyword-tailored 1-page resume generation (step 0, when opted in by config + policy)
        tailored_meta: dict[str, Any] | None = None
        tailored_resume_path: str | None = str(job.get("resume_path") or "").strip() or None
        if (
            step_index == 0
            and config.apply.tailor_resume
            and config.resume_builder.enabled
            and profile.policy.get("allow_tailored_resumes")
        ):
            try:
                built = build_tailored_resume(
                    title=str(job.get("title") or ""),
                    company=str(job.get("company") or ""),
                    description=description,
                    application_id=job_id,
                    profile=profile,
                    bank_path=config.resume_builder.bank_path,
                    output_dir=config.resume_builder.output_dir,
                    pdflatex_bin=config.resume_builder.pdflatex_bin,
                    compile_pdf=True,
                )
                tailored_resume_path = str(built.pdf_path)
                apply_queue.set_resume_path(
                    job_id, tailored_resume_path, db_path=str(config.apply_db)
                )
                tailored_meta = {
                    "value_from": "computed.tailored_resume_pdf",
                    "page_count": built.page_count,
                    "ats_score_before": round(built.ats_score_before, 4),
                    "ats_score_after": round(built.ats_score_after, 4),
                    "ats_delta": round(built.ats_score_after - built.ats_score_before, 4),
                    "matched_keywords": built.matched_keywords[:20],
                    "selected_projects": built.selected_projects,
                }
                ctx.log("apply.resume_tailored", {"application_id": job_id, **tailored_meta})
            except (ResumeBuildError, OSError, ValueError) as error:
                ctx.log(
                    "apply.resume_tailor_fallback",
                    {"application_id": job_id, "error": str(error)[:300]},
                )

        # 2. Form predump (preserving session cookies for multi-step portals)
        job_file = _write_job_file(ctx.run_dir, job)
        snapshot: dict[str, Any] | None = None
        snapshot_error = ""
        if config.apply.predump:
            try:
                with _with_storage_state(storage_state):
                    snapshot = apply_runner.run_dump(
                        job_file, ctx.run_dir / "dump.json", timeout=100
                    )
            except Exception as error:  # noqa: BLE001 - a failed predump is context, not a task failure
                snapshot_error = str(error)[:300]

        # 3. Pre-infer answers (standard + vague questions) from config + JD
        inferred_summary: dict[str, Any] | None = None
        if config.apply.infer_vague_questions and isinstance(snapshot, dict) and snapshot.get("fields"):
            snippet_desc = "\n\n".join(
                part for part in (description, str(snapshot.get("body_snippet") or "").strip()) if part
            )
            report = infer_form_answers(
                snapshot.get("fields") or [],
                profile,
                job=job,
                description=snippet_desc,
                tailored_resume_path=tailored_resume_path,
            )
            save_inferred_store(_inferred_path(config, job_id), report, merge=True)
            inferred_summary = report.redacted_payload()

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
            "jd_excerpt": description[:4000] if description else "",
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
            "step_index": step_index,
            "max_steps": config.apply.max_steps,
            "previous_page_digest": str(ctx.payload.get("previous_page_digest") or ""),
            "mode": config.apply.mode,
            "submit_allowed": bool(config.apply.submit),
            "policy": {
                "full_auto_submit": bool(policy.get("full_auto_submit")),
                "allow_tailored_resumes": bool(policy.get("allow_tailored_resumes")),
                "verification_code_access_confirmed": bool(
                    policy.get("verification_code_access_confirmed")
                ),
                "account_creation_confirmed": bool(policy.get("account_creation_confirmed")),
                "work_authorization": policy.get("work_authorization"),
                "salary_expectations": policy.get("salary_expectations"),
                "optional_self_identification": policy.get("optional_self_identification"),
                "approved_upload_basenames": [
                    Path(str(item)).name for item in policy.get("approved_uploads") or []
                ],
            },
            "tailored_resume": tailored_meta,
            "inferred_answers": inferred_summary,
            "profile_catalog": profile_catalog(profile, policy),
            "form_snapshot": _compact_snapshot(snapshot),
            "form_snapshot_error": snapshot_error,
            "tool_contract": {
                "jobscan_application_get": "re-read the queue row",
                "jobscan_form_dump": "run the deterministic form inspector",
                "jobscan_resume_build": "build/rebuild a verified 1-page ATS-tailored PDF resume from JD text or focus keywords; use value_from 'computed.tailored_resume_pdf'",
                "jobscan_infer_answers": "infer answers for vague/compound/dropdown/open-ended form questions from config; returns value_from 'inferred.<key>'",
                "jobscan_plan_validate": "validate a candidate plan without submitting",
                "jobscan_profile_catalog": "list value_from paths and non-PII candidate_facts (no PII values)",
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
                "more_steps": "true when the portal continues past the last planned step (e.g. clicked Next/Continue)",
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
                "step_index": step_index,
                "fields": len((snapshot or {}).get("fields") or []),
                "tailored_resume": bool(tailored_meta),
                "inferred_count": len((inferred_summary or {}).get("answers") or []),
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

        job_id = int(ctx.payload.get("application_id") or 0)
        job_hint = apply_queue.get_job(job_id, db_path=str(ctx.config.apply_db)) or {}
        description = _fetch_jd(ctx.config, job_hint) if job_hint else ""
        inferred_values = load_inferred_values(_inferred_path(ctx.config, job_id))

        try:
            profile = Profile.load(ctx.config.profile, ctx.config.policy)
        except ProfileError as error:
            raise PlanError(f"profile is not usable: {error}") from error
        try:
            resolved = resolve_plan_values(
                plan,
                profile,
                profile.policy,
                job=job_hint,
                description=description,
                inferred_values=inferred_values,
                tailored_resume_path=job_hint.get("resume_path"),
            )
        except PlanError as error:
            return self._mark_review(ctx, f"plan references an unavailable value: {error}", payload)
        original_path = ctx.write_json("plan.original.json", plan)
        resolved_path = ctx.write_json("plan.resolved.json", resolved)
        ctx.artifact(original_path, "plan_original")
        ctx.artifact(resolved_path, "plan_resolved")

        outdir = ctx.run_dir / "engine"
        outdir.mkdir(parents=True, exist_ok=True)
        auto_mode = ctx.config.apply.mode == "auto"
        submit = bool(ctx.config.apply.submit and auto_mode)
        more_steps = bool(payload.get("more_steps"))
        step_index = int(ctx.payload.get("step_index") or 0)
        storage_state = str(ctx.payload.get("storage_state") or "").strip() or None

        portal = default_registry().match(
            str(job_hint.get("url") or ""),
            str(job_hint.get("ats") or ""),
        )
        # Optional portal allowlist for autonomous submission
        if submit and ctx.config.apply.auto_submit_portals:
            allowed_portals = {p.casefold() for p in ctx.config.apply.auto_submit_portals}
            if portal.name.casefold() not in allowed_portals:
                return self._mark_review(
                    ctx,
                    f"portal '{portal.name}' is not in apply.auto_submit_portals",
                    payload,
                )

        # The model never gets to author the irreversible click. Strip any
        # submit-shaped click it proposed, then append exactly one deterministic
        # submit control in auto mode on the final step.
        resolved = _without_submit_actions(resolved)

        # Policy-gated account / verification code controls in auto mode
        if auto_mode:
            has_verify = any(
                step.get("action") == "verify_code" for step in resolved.get("actions") or []
            )
            has_create = any(
                step.get("action") == "create_account" for step in resolved.get("actions") or []
            )
            if has_verify and not (
                ctx.config.apply.allow_verify_code
                and profile.policy.get("verification_code_access_confirmed")
            ):
                return self._mark_review(
                    ctx,
                    "auto mode refused verify_code because policy/config does not confirm it",
                    payload,
                )
            if has_create and not (
                ctx.config.apply.allow_account_creation
                and profile.policy.get("account_creation_confirmed")
            ):
                return self._mark_review(
                    ctx,
                    "auto mode refused an account creation action; review required",
                    payload,
                )

        # Autonomous multi-step progression: execute the non-submit step, verify
        # the page advanced, persist cookies/session, and enqueue step N+1.
        if auto_mode and more_steps:
            return self._advance_multistep(
                ctx,
                run,
                job_id=job_id,
                job=job_hint,
                resolved=resolved,
                outdir=outdir,
                step_index=step_index,
                storage_state=storage_state,
                payload=payload,
            )

        if submit:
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
                    "step_index": step_index,
                    "more_steps": more_steps,
                },
            )

        if ctx.lease_token and not ledger.heartbeat(
            ctx.conn, ctx.task_id, ctx.lease_token, lease_seconds=ctx.config.lease_seconds
        ):
            return {"status": "lease_lost", "reason": "task lease expired before submission"}

        result = claim_and_execute_submission(
            config=ctx.config,
            job_id=job_id,
            plan=resolved,
            timeout=min(900, ctx.config.timeout_seconds),
            log=ctx.log,
            storage_state=storage_state,
        )
        if isinstance(result.get("evidence"), dict):
            evidence_path = ctx.write_json("confirmation.json", result["evidence"])
            ctx.artifact(evidence_path, "confirmation")
        return result

    def _advance_multistep(
        self,
        ctx: TaskContext,
        run: OpenCodeRun,
        *,
        job_id: int,
        job: dict[str, Any],
        resolved: dict[str, Any],
        outdir: Path,
        step_index: int,
        storage_state: str | None,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        next_step = step_index + 1
        if next_step >= ctx.config.apply.max_steps:
            return self._mark_review(
                ctx,
                f"multi-step application reached max_steps ({ctx.config.apply.max_steps})",
                payload,
            )
        final_path = ctx.write_json("plan.final.json", resolved)
        ctx.artifact(final_path, "plan_final")
        try:
            apply_runner.validate_plan(resolved, outdir, submit=False)
        except ValueError as error:
            return self._mark_review(
                ctx, f"step {step_index} failed deterministic validation: {error}", payload
            )

        if ctx.lease_token and not ledger.heartbeat(
            ctx.conn, ctx.task_id, ctx.lease_token, lease_seconds=ctx.config.lease_seconds
        ):
            return {"status": "lease_lost", "reason": "task lease expired before step execution"}

        session_file = Path(storage_state) if storage_state else _session_path(ctx.config, job_id)
        step_job_file = _write_job_file(outdir, job)
        step_plan_file = outdir / f"step-{step_index}.plan.json"
        step_plan_file.write_text(json.dumps(resolved, indent=2, sort_keys=True), encoding="utf-8")

        try:
            with _with_storage_state(session_file):
                output = apply_runner.run_fill(
                    step_job_file,
                    step_plan_file,
                    outdir,
                    submit=False,
                    timeout=min(300, ctx.config.timeout_seconds),
                )
            (outdir / f"step-{step_index}.output.jsonl").write_text(output, encoding="utf-8")
            with _with_storage_state(session_file):
                next_dump = apply_runner.run_dump(
                    step_job_file, outdir / f"step-{next_step}.dump.json", timeout=100
                )
        except Exception as error:  # noqa: BLE001
            return self._mark_review(
                ctx,
                f"multi-step execution failed at step {step_index}: {type(error).__name__}: {error}",
                payload,
            )

        previous_digest = str(ctx.payload.get("previous_page_digest") or "")
        new_digest = _snapshot_digest(next_dump)
        if previous_digest and new_digest and new_digest == previous_digest:
            return self._mark_review(
                ctx,
                f"multi-step portal did not advance after step {step_index} (unchanged page digest)",
                payload,
            )

        next_key = f"apply:{job_id}:s{next_step}"
        next_task = ledger.enqueue(
            ctx.conn,
            "apply",
            next_key,
            {
                "application_id": job_id,
                "mode": ctx.config.apply.mode,
                "step_index": next_step,
                "turn": 1,
                "storage_state": str(session_file),
                "previous_page_digest": new_digest,
            },
            priority=int(float(job.get("match_score") or 0) * 100) + 10,
            max_attempts=ctx.config.max_attempts,
            requeue=True,
        )
        # Preserve the durable conversation id if available so the next step keeps context
        if run.session_id and next_task.get("id"):
            ctx.conn.execute(
                "UPDATE tasks SET session_id=? WHERE id=? AND (session_id IS NULL OR session_id='')",
                (str(run.session_id), int(next_task["id"])),
            )
            ctx.conn.commit()
        ctx.log(
            "apply.step_advanced",
            {
                "application_id": job_id,
                "step_index": step_index,
                "next_step_index": next_step,
                "next_task_id": next_task.get("id"),
                "page_digest": new_digest[:16],
            },
        )
        return {
            "status": "step_advanced",
            "application_id": job_id,
            "step_index": step_index,
            "next_step_index": next_step,
            "next_task_id": next_task.get("id"),
            "page_digest": new_digest,
            "plan_path": str(final_path),
            "more_steps": True,
        }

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
    storage_state: str | Path | None = None,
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
        with _with_storage_state(storage_state):
            apply_runner._deterministic_preflight(engine_job, plan)
        authorization = engine_dir / "authorization.json"
        apply_queue.write_submission_authorization(
            job_id, token, authorization, db_path=str(config.apply_db)
        )
        boundary_crossed = True
        with _with_storage_state(storage_state):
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
        "openers": (snapshot.get("openers") or [])[:10],
    }


def _normalize_step_target(step: dict[str, Any]) -> None:
    """Normalize dict-shaped targets emitted by some models into flat fields.

    E.g. ``{"target": {"selector": "input#x", "section": "Personal"}}`` ->
    ``{"target": "input#x", "section": "Personal"}``.
    """
    raw = step.get("target")
    if not isinstance(raw, dict):
        return
    selector = str(raw.get("selector") or raw.get("target") or raw.get("css") or "").strip()
    if not selector and raw.get("label"):
        selector = f"@label|{str(raw['label']).strip()}"
    elif not selector and raw.get("button"):
        selector = f"@button|{str(raw['button']).strip()}"
    if not selector:
        raise PlanError(f"object target is missing selector/label: {raw}")
    step["target"] = selector
    if raw.get("section") and not step.get("section"):
        step["section"] = str(raw["section"]).strip()
    if raw.get("scope") and not step.get("scope"):
        step["scope"] = str(raw["scope"]).strip()


def resolve_plan_values(
    plan: dict[str, Any],
    profile: Profile,
    policy: dict[str, Any],
    *,
    job: dict[str, Any] | None = None,
    description: str = "",
    inferred_values: dict[str, Any] | None = None,
    tailored_resume_path: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve ``value_from`` references locally, before validation.

    The model never sees the raw PII profile values.  A missing or disallowed
    path is a plan error, not a blank field, so an unanswerable question is
    surfaced rather than guessed.
    """
    resolved = copy.deepcopy(plan)
    actions = resolved.get("actions")
    if not isinstance(actions, list):
        raise PlanError("plan.actions must be a list")
    for index, step in enumerate(actions):
        if not isinstance(step, dict):
            raise PlanError(f"action {index} is not an object")
        _normalize_step_target(step)
        reference = step.pop("value_from", None)
        if reference is None:
            continue
        if "value" in step:
            raise PlanError(f"action {index} has both value and value_from")
        step["value"] = resolve_profile_path(
            str(reference),
            profile,
            policy,
            job=job,
            description=description,
            inferred_values=inferred_values,
            tailored_resume_path=tailored_resume_path,
        )
    return resolved


def resolve_profile_path(
    reference: str,
    profile: Profile,
    policy: dict[str, Any],
    *,
    job: dict[str, Any] | None = None,
    description: str = "",
    inferred_values: dict[str, Any] | None = None,
    tailored_resume_path: str | Path | None = None,
) -> Any:
    text = str(reference or "").strip()
    if not text:
        raise PlanError("empty value_from reference")
    if text.startswith("profile."):
        value = profile.get(text[len("profile.") :])
    elif text.startswith("policy."):
        value = profile.policy_get(text[len("policy.") :])
    elif text.startswith("computed."):
        value = _computed(
            text[len("computed.") :],
            profile,
            policy,
            job=job,
            description=description,
            tailored_resume_path=tailored_resume_path,
        )
    elif text.startswith("inferred."):
        key = text[len("inferred.") :]
        if not inferred_values or key not in inferred_values:
            raise PlanError(f"inferred answer key not found: {text}")
        value = inferred_values[key]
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
    """Split a combined month/year value into (month name, year)."""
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


def _computed(
    name: str,
    profile: Profile,
    policy: dict[str, Any],
    *,
    job: dict[str, Any] | None = None,
    description: str = "",
    tailored_resume_path: str | Path | None = None,
) -> Any:
    job = job or {}
    title = str(job.get("title") or "")
    company = str(job.get("company") or "")
    date_sources = {
        "start_month": "education.start_month_year",
        "start_year": "education.start_month_year",
        "grad_month": "education.grad_month_year",
        "grad_year": "education.grad_month_year",
    }
    if name in date_sources:
        month, year = _split_month_year(profile.get(date_sources[name]))
        return month if name.endswith("month") else year

    if name == "grad_date_iso":
        month_name, year = _split_month_year(profile.get("education.grad_month_year"))
        month_num = _MONTHS.index(month_name) + 1
        return f"{year}-{month_num:02d}-01"

    if name == "earliest_start_iso":
        raw = str(profile.get("availability.earliest_start_date") or "").strip()
        m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", raw)
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else raw

    if name in {"tailored_resume_pdf", "resume_pdf"}:
        if tailored_resume_path and profile.is_approved_upload(tailored_resume_path):
            return str(Path(tailored_resume_path).resolve())
        selected = profile.select_resume(title, description)
        if selected and profile.is_approved_upload(selected):
            return str(selected)
        return profile.get("uploads.resume_pdf")

    if name == "cover_letter":
        return synthesize_cover_letter(
            profile, title=title, company=company, description=description
        )
    if name == "why_company":
        return synthesize_why_company(
            profile, title=title, company=company, description=description
        )
    if name == "about_me":
        return synthesize_about_me(profile, title=title, description=description)

    if name == "most_recent_employer":
        exps = profile.get("experience") or []
        return exps[0].get("company") if isinstance(exps, list) and exps and isinstance(exps[0], dict) else ""
    if name == "most_recent_title":
        exps = profile.get("experience") or []
        return exps[0].get("title") if isinstance(exps, list) and exps and isinstance(exps[0], dict) else ""

    if name == "expected_annual_sgd":
        monthly = profile.get("salary.expected_monthly_sgd")
        if monthly in (None, ""):
            raise PlanError("salary.expected_monthly_sgd is unset")
        return str(int(float(monthly)) * 12)

    if name == "total_experience_years":
        return "0"

    if name == "skills_csv":
        skills = profile.get("skills")
        items: list[str] = []
        if isinstance(skills, dict):
            for k, vals in skills.items():
                if k != "languages_human" and isinstance(vals, list):
                    items.extend(str(v) for v in vals)
        elif isinstance(skills, list):
            items.extend(str(v) for v in skills)
        return ", ".join(items)

    if name == "languages_csv":
        langs = profile.get("skills.languages_human") or list((profile.get("language_proficiency") or {}).keys())
        return ", ".join(str(v) for v in langs) if isinstance(langs, list) else str(langs or "")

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
        "sponsorship_yes_no": "Yes" if profile.needs_sponsorship else "No",
        "authorized_without_sponsorship_yes_no": (
            "Yes" if profile.get("work_authorization.unrestricted_right_to_work") else "No"
        ),
        "currently_employed_yes_no": (
            "Yes" if profile.get("employment_status.currently_employed") else "No"
        ),
        "citizen_or_pr_yes_no": str(profile.get("residency.is_citizen_or_pr") or "No"),
    }
    if name not in mapping:
        raise PlanError(f"unknown computed value: {name}")
    return mapping[name]


def cleanup_temp(path: str | Path) -> None:
    """Best-effort removal of an engine temp dir (kept on failure for audit)."""
    target = Path(path)
    if target.is_dir() and target.name.startswith("sg-grad-scanner-agent-"):
        shutil.rmtree(target, ignore_errors=True)
