#!/usr/bin/env python3
"""Shell-safe wrapper around the job application Playwright engines."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

import registry_cli
import safe_connect_proxy

from . import queue as application_queue

ENGINE_DIR = Path(__file__).resolve().parent / "engine"
DUMP_ENGINE = ENGINE_DIR / "jobform_dump.mjs"
FILL_ENGINE = ENGINE_DIR / "jobform_fill.mjs"
POLICY_PATH = Path("/home/kavin/jobscan/application_policy.json")
PROFILE_PATH = Path(os.environ.get("JOBSCAN_PROFILE", "/home/kavin/jobscan/application_config.json"))
GOOGLE_SETUP = Path("/home/kavin/.hermes/skills/productivity/google-workspace/scripts/setup.py")
GOOGLE_PY = Path("/home/kavin/.hermes/skills/productivity/google-workspace/.venv/bin/python")
FETCH_CODE = ENGINE_DIR / "fetch_code.py"
# Uploadable artifacts come from application_policy.json approved_uploads, so the
# resume, its per-role variants and the transcript can each be used without an
# engine edit. The allowlist fails closed: no list, or a listed file that is not on
# disk, means no upload is permitted.
ALLOWED_ACTIONS = {
    "wait", "reload", "fill", "type", "select", "check", "upload", "click", "pick_option", "probe",
    "textdump", "dump", "create_account", "verify_code",
}
CLICK_LABEL = re.compile(
    r"apply|submit|verify|confirm|next|continue|save|agree|accept|"
    r"create account|sign up|sign in|register|send code|resend|"
    # Multi-section portals open their sub-forms with their own controls (Workday's
    # My Experience sections use Add for work experience, education and websites) and
    # editing a completed section means stepping back through the flow with Back.
    # Destructive words (cancel, withdraw, delete, remove) are rejected before this.
    r"add|edit|back",
    re.I,
)
SUBMIT_LABEL = re.compile(r"submit|send application|apply(?: now)?", re.I)
ACCOUNT_CREATE = re.compile(r"create account|sign up|register", re.I)
DESTRUCTIVE_CLICK = re.compile(
    r"delete|remove|withdraw|cancel|purchase|pay|sign out", re.I
)


def _load_job(job_file):
    payload = json.loads(Path(job_file).read_text())
    if not isinstance(payload, dict) or not isinstance(payload.get("url"), str):
        raise ValueError("job file must contain a url")
    if not payload["url"].lower().startswith("https://"):
        raise ValueError("application URLs must use HTTPS")
    registry_cli.validate_careers_url(payload["url"])
    return payload


def _atomic_write(path, content):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}-", dir=target.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _execute(command, timeout, extra_env=None):
    with safe_connect_proxy.safe_proxy() as proxy:
        environment = os.environ.copy()
        environment["JOBFORM_PROXY"] = proxy
        environment.update(extra_env or {})
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=environment,
        )
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "runner failed").strip()[-2000:]
        raise RuntimeError(message)
    return result.stdout


def _approved_uploads():
    """Policy allowlist of artifacts that may be uploaded to a form. Fails closed."""
    try:
        policy = json.loads(POLICY_PATH.read_text())
    except (OSError, ValueError) as error:
        raise ValueError(f"upload policy is unreadable: {error}") from error
    entries = policy.get("approved_uploads")
    if not isinstance(entries, list) or not entries:
        raise ValueError("policy lists no approved upload artifacts")
    allowed = set()
    for entry in entries:
        text = str(entry or "").strip()
        if not text:
            continue
        artifact = Path(text).expanduser()
        if artifact.is_file():
            allowed.add(artifact.resolve())
    if not allowed:
        raise ValueError("no approved upload artifact exists on disk")
    return allowed


def validate_plan(plan, outdir, submit=False):
    if not isinstance(plan, dict) or not isinstance(plan.get("actions"), list):
        raise ValueError("plan must contain an actions list")
    if len(plan["actions"]) > 100:
        raise ValueError("plan has too many actions")
    submit_clicks = 0
    submit_index = -1
    first_submit_index = -1
    code_confirm_submit = False
    approved_uploads = None
    for index, step in enumerate(plan["actions"]):
        if not isinstance(step, dict) or step.get("action") not in ALLOWED_ACTIONS:
            raise ValueError(f"unsupported action at index {index}")
        action = step["action"]
        target = str(step.get("target") or "")
        if "nth" in step:
            raise ValueError("nth selectors are not allowed")
        scope = step.get("scope")
        if scope is not None:
            # A scope narrows the search to one container so a label shared by several
            # controls (three Workday "Add" buttons) can still be targeted exactly,
            # without positional nth selectors.
            if not isinstance(scope, str) or not scope.strip() or len(scope) > 200:
                raise ValueError("action scope must be a bounded CSS selector")
            if "nth" in scope:
                raise ValueError("positional scope selectors are not allowed")
        if "optional" in step and not isinstance(step["optional"], bool):
            raise ValueError("optional must be a boolean")
        section = step.get("section")
        if section is not None:
            # Semantic scope: the control under a named section heading. Workday renders
            # one identical "Add" per section, so the heading is the only stable handle.
            if not isinstance(section, str) or not section.strip() or len(section) > 60:
                raise ValueError("action section must be a short section heading")
            if re.search(r"[<>]", section):
                raise ValueError("action section must be plain text")
        if len(target) > 500:
            raise ValueError("action target is too long")
        if target.startswith("@label|") and not re.fullmatch(
            r"@label\|[A-Za-z0-9 /'&,:.?()\-]{2,160}", target
        ):
            raise ValueError("label targets must be literal and narrowly scoped")
        targeted = {"fill", "select", "check", "upload", "click", "type"}
        if action in targeted and not target:
            raise ValueError(f"{action} requires a target")
        if action in {"fill", "select", "type"} and not isinstance(
            step.get("value"), (str, int, float)
        ):
            raise ValueError(f"{action} requires a scalar value")
        if action == "upload":
            if approved_uploads is None:
                approved_uploads = _approved_uploads()
            requested = Path(str(step.get("value") or "")).expanduser()
            if not requested.is_file() or requested.resolve() not in approved_uploads:
                raise ValueError("upload path is not an approved profile artifact")
        if action == "pick_option":
            # Workday-style custom dropdown: literal control target plus the option text.
            if not target.startswith(("@label|", "@button|")):
                raise ValueError("pick_option requires a literal @label or @button target")
            if not re.fullmatch(r"@(?:label|button)\|[A-Za-z0-9 /'&,:.?()+-]{2,160}", target):
                raise ValueError("pick_option target must be literal and narrowly scoped")
            choice = str(step.get("value") or "").strip()
            if not choice or len(choice) > 120:
                raise ValueError("pick_option requires a bounded value")
            if DESTRUCTIVE_CLICK.search(choice):
                raise ValueError("pick_option value is destructive")
        if action == "check":
            # A literal label is the normal form. A raw element selector is accepted only
            # together with an explicit scope, which keeps it narrow (a specific container
            # such as Workday's formField-acceptTermsAndAgreements) and never positional.
            if not target.startswith("@label|") and not (
                step.get("scope") and re.fullmatch(r"[A-Za-z0-9 \[\]=\"'.\-_#:()*^$|]+", target)
            ):
                raise ValueError("check requires an exact literal label target")
        if action == "click":
            if not re.fullmatch(r"@button\|[A-Za-z0-9 /'&,:.-]{2,120}", target):
                raise ValueError("clicks require a literal @button target")
            if re.search(r"delete|remove|withdraw|cancel|purchase|pay|sign out", target, re.I):
                raise ValueError("destructive click target is forbidden")
            if not CLICK_LABEL.search(target[8:]):
                raise ValueError("click target is not an approved form control")
            if SUBMIT_LABEL.search(target[8:]):
                if step.get("optional"):
                    raise ValueError("a submit click cannot be optional")
                submit_clicks += 1
                if first_submit_index < 0:
                    first_submit_index = index
                submit_index = index
        if action == "create_account":
            if not re.fullmatch(r"@button\|[A-Za-z0-9 /'&,:.-]{2,120}", target):
                raise ValueError("create_account requires a literal @button target")
            label = target[8:]
            if DESTRUCTIVE_CLICK.search(label):
                raise ValueError("create_account target is destructive")
            if not ACCOUNT_CREATE.search(label):
                raise ValueError("create_account target is not an account-creation control")
        if action == "verify_code":
            field = str(step.get("field") or "")
            confirm = str(step.get("confirm") or "")
            if not field or len(field) > 300:
                raise ValueError("verify_code requires a bounded field target")
            if not re.fullmatch(r"@button\|[A-Za-z0-9 /'&,:.?-]{2,120}", confirm):
                raise ValueError("verify_code confirm must be a literal @button target")
            clabel = confirm[8:]
            if DESTRUCTIVE_CLICK.search(clabel):
                raise ValueError("verify_code confirm is destructive")
            if not CLICK_LABEL.search(clabel):
                raise ValueError("verify_code confirm is not an approved control")
            if SUBMIT_LABEL.search(clabel):
                submit_clicks += 1
                submit_index = index
                code_confirm_submit = True
            if not str(step.get("gmail_query") or "").strip() or len(str(step.get("gmail_query"))) > 300:
                raise ValueError("verify_code requires a bounded gmail_query")
            if not 0 <= int(step.get("max_wait_ms") or 90000) <= 240000:
                raise ValueError("verify_code wait exceeds the time limit")
            if "code" in step or "code_file" in step or "value" in step:
                raise ValueError("verification code must not be embedded in the plan")
        if action == "wait" and not 0 <= int(step.get("ms") or 1000) <= 15000:
            raise ValueError("wait exceeds 15 seconds")

    if not submit and code_confirm_submit:
        raise ValueError(
            "a preview plan must not carry a submit-labeled verify_code confirm"
        )
    if submit:
        # Greenhouse's human check is a legitimate two-stage shape: the first
        # submit click reveals a code gate WITHOUT filing, the verify_code
        # confirm (itself submit-labeled) is the real filing click. Any other
        # plan files on exactly one submit click.
        if code_confirm_submit:
            if submit_clicks != 2:
                raise ValueError(
                    "a code-confirm plan must contain exactly two submit clicks: "
                    "the gate-revealing click and the verify_code confirm"
                )
            if first_submit_index >= submit_index:
                raise ValueError("the gate-revealing click must precede the verify_code step")
        elif submit_clicks != 1:
            raise ValueError("submit plan must contain exactly one explicit submit click")
        if not any(
            step.get("action") == "textdump" for step in plan["actions"][submit_index + 1:]
        ):
            raise ValueError("submit plan must capture confirmation text after the click")
    return plan


def _target_matches(target, label):
    pattern = str(target or "").removeprefix("@label|")
    pattern = " ".join(pattern.split()).casefold()
    label = " ".join(str(label or "").split()).casefold()
    if pattern == label:
        return True
    # The fill engine resolves @label| targets by prefix - a long legal
    # notice (a 481-char PDPA label) is targeted by its opening phrase -
    # so the completeness check must accept exactly the same match the
    # engine will execute.  A wrong-but-prefixing target still fails loudly
    # at run time when the engine cannot resolve it.
    return bool(pattern) and label.startswith(pattern)


def _origin(url):
    parsed = urllib.parse.urlsplit(str(url))
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    return parsed.scheme.lower(), (parsed.hostname or "").lower(), port


def _gmail_authenticated():
    auth = subprocess.run(
        [str(GOOGLE_PY), str(GOOGLE_SETUP), "--check"],
        capture_output=True, text=True, timeout=40, check=False,
    )
    return auth.returncode == 0 and "AUTHENTICATED" in auth.stdout


def _stored_expected_salary():
    """The single pre-approved monthly salary number, or "" when unset.

    The profile guide promises ``expected_monthly_sgd`` is used for required
    numeric salary fields; the preflight honours exactly that value and no
    other, so the agent still cannot invent or negotiate a number.
    """
    try:
        profile = json.loads(PROFILE_PATH.read_text())
    except (OSError, ValueError):
        return ""
    stored = (profile.get("salary") or {}).get("expected_monthly_sgd")
    return "" if stored is None else str(stored)


def _deterministic_preflight(job_file, plan):
    policy = json.loads(POLICY_PATH.read_text())
    if not policy.get("full_auto_submit"):
        raise ValueError("full-auto submission is disabled by policy")
    for step in plan["actions"]:
        target = str(step.get("target") or "")
        value = str(step.get("value") or "").strip()
        if re.search(r"\be-?mail\b", target, re.I) and step["action"] == "fill":
            if value.casefold() != str(policy["application_email"]).casefold():
                raise ValueError("application email differs from approved policy")
        if re.search(r"sponsor|work eligib|work author", target, re.I):
            if not re.search(r"needs? sponsorship|require sponsorship|^yes$", value, re.I):
                raise ValueError("work-authorization answer contradicts sponsorship policy")
        if re.search(r"salary|compensation", target, re.I):
            # Never invent numbers: the only salary answers allowed are the
            # policy's standing answer, blank/open, and the ONE number the
            # candidate stored (profile salary.expected_monthly_sgd, which the
            # profile guide promises is used for required numeric fields).
            allowed = {"", "open"}
            for extra in (policy.get("salary_expectations"), _stored_expected_salary()):
                text_value = str(extra or "").strip().casefold()
                if text_value:
                    allowed.add(text_value)
            if value.casefold() not in allowed:
                raise ValueError("salary answer contradicts policy")

    with tempfile.TemporaryDirectory(prefix="application-preflight-") as temporary:
        dump = run_dump(job_file, Path(temporary) / "dump.json")
    required = []
    for field in dump.get("fields") or []:
        label = str(field.get("label") or "").strip().rstrip("*").strip()
        if field.get("req") and label and label.casefold() not in {"select...", "select"}:
            required.append(label)
    targets = [step.get("target") for step in plan["actions"] if step.get("target")]
    missing = [label for label in required if not any(_target_matches(target, label) for target in targets)]
    if missing:
        raise ValueError("required fields are not resolved: " + ", ".join(missing[:8]))

    actions = plan["actions"]
    uses_verify = any(s.get("action") == "verify_code" for s in actions)
    uses_creation = any(s.get("action") == "create_account" for s in actions)
    is_greenhouse = "greenhouse" in (dump.get("portal_fingerprints") or [])
    if uses_verify and not policy.get("verification_code_access_confirmed"):
        raise ValueError("verification-code mailbox access is not approved by policy")
    if is_greenhouse and not policy.get("greenhouse_code_access_confirmed"):
        raise ValueError("Greenhouse code mailbox access is not approved")
    if uses_creation and not policy.get("account_creation_confirmed"):
        raise ValueError("account creation is not approved by policy")
    if (uses_verify or uses_creation or is_greenhouse) and not _gmail_authenticated():
        raise ValueError("Gmail OAuth is not authenticated for verification codes")
    return dump


def _json_objects(text):
    decoder = json.JSONDecoder()
    objects = []
    position = 0
    while position < len(text):
        start = text.find("{", position)
        if start < 0:
            break
        try:
            value, end = decoder.raw_decode(text, start)
            if isinstance(value, dict):
                objects.append(value)
            position = end
        except json.JSONDecodeError:
            position = start + 1
    return objects


def build_confirmation_evidence(job_file, output_file):
    job = json.loads(Path(job_file).read_text())
    objects = _json_objects(Path(output_file).read_text())
    final = next((item for item in reversed(objects) if item.get("status") in {"done", "failed"}), None)
    texts = [item for item in objects if item.get("event") == "text_after_submit"]
    final_text = texts[-1] if texts else {}
    confirmation_text = str(final_text.get("text") or "").strip()
    if not final or final.get("status") != "done" or final.get("submitted") is not True:
        raise ValueError("runner output does not prove a submission click")
    if final.get("errors"):
        raise ValueError("runner output contains validation errors")
    if not re.search(
        r"thank you.{0,100}application|(?:we have )?received your application|"
        r"your application (?:has been|was|is) (?:received|submitted)|"
        r"application successfully submitted|"
        # Added for Greenhouse boards, whose confirmation copy is
        # "Thanks for your application" / "Thank you for your interest";
        # each phrase was verified absent from this portal's pre-submit
        # page text, so a failed click cannot match them here.
        r"thanks? for your application|thank you for your interest|"
        r"successfully applied|your application is complete",
        confirmation_text, re.I,
    ):
        raise ValueError("runner output lacks explicit confirmation text")
    screenshots = [entry.get("screenshot") for entry in final.get("log") or [] if entry.get("screenshot")]
    if not screenshots:
        raise ValueError("runner output lacks a confirmation artifact")
    artifact = Path(screenshots[-1]).resolve()
    if not artifact.is_relative_to(Path(output_file).resolve().parent) or not artifact.is_file():
        raise ValueError("confirmation artifact is outside RUN_DIR or missing")
    final_url = str(final.get("final_url") or "")
    if not final_url.startswith("https://"):
        raise ValueError("confirmation final URL is not HTTPS")
    if _origin(final_url) != _origin(str(job.get("url") or "")):
        raise ValueError("confirmation URL is not bound to the queued job origin")
    if _origin(str(final_text.get("url") or "")) != _origin(str(job.get("url") or "")):
        raise ValueError("confirmation text came from a cross-origin frame")
    return {
        "kind": "confirmation_page",
        "job_id": job.get("source_job_id"),
        "final_url": final_url,
        "confirmation_text": confirmation_text[:1000],
        "artifact_path": str(artifact),
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
    }


def run_dump(job_file, output_file, timeout=100):
    job = _load_job(job_file)
    environment = {}
    if os.environ.get("JOBFORM_STORAGE"):
        # reuse the authenticated session when one is persisted, so a multi-step portal
        # dumps the step it is actually sitting on
        environment["JOBFORM_STORAGE"] = os.environ["JOBFORM_STORAGE"]
    stdout = _execute(["node", str(DUMP_ENGINE), job["url"], "90000"], timeout, extra_env=environment)
    parsed = json.loads(stdout)
    if not isinstance(parsed, dict):
        raise ValueError("dump engine output must be a JSON object")
    _atomic_write(output_file, stdout)
    return parsed


def run_fill(job_file, plan_file, outdir, submit=False, timeout=180, authorization=None):
    job = _load_job(job_file)
    plan = json.loads(Path(plan_file).read_text())
    validate_plan(plan, outdir, submit=submit)
    if submit:
        if not authorization:
            raise ValueError("submission authorization is required")
        application_queue.verify_submission_authorization(authorization, job["url"])
        _deterministic_preflight(job_file, plan)
        application_queue.verify_submission_authorization(authorization, job["url"])
    command = [
        "node", str(FILL_ENGINE), job["url"], str(plan_file),
        "--outdir", str(outdir),
    ]
    if submit:
        command.append("--submit")
    environment = {}
    if submit:
        environment = {
            "JOBFORM_AUTHORIZATION": str(Path(authorization).resolve()),
            # Script-mode launcher, not queue.py itself: the engine runs
            # `python3 <this> verify-authorization ...` and plain script mode
            # cannot import queue.py's repo-root dependencies.
            "JOBFORM_QUEUE_CLI": str(Path(__file__).resolve().parent / "queue_cli.py"),
        }
    environment["JOBFORM_CODE_FETCH"] = f"{GOOGLE_PY} {FETCH_CODE}"
    if os.environ.get("JOBFORM_STORAGE"):
        environment["JOBFORM_STORAGE"] = os.environ["JOBFORM_STORAGE"]
    return _execute(command, timeout, extra_env=environment)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    dump = sub.add_parser("dump")
    dump.add_argument("job_file")
    dump.add_argument("output_file")
    fill = sub.add_parser("fill")
    fill.add_argument("job_file")
    fill.add_argument("plan_file")
    fill.add_argument("outdir")
    fill.add_argument("--submit", action="store_true")
    fill.add_argument("--result")
    fill.add_argument("--authorization")
    # SPA plans that walk several steps legitimately need more than the default.
    fill.add_argument("--timeout", type=int, default=180)
    evidence = sub.add_parser("evidence")
    evidence.add_argument("job_file")
    evidence.add_argument("output_file")
    evidence.add_argument("evidence_file")
    args = parser.parse_args(argv)
    if args.command == "dump":
        result = run_dump(args.job_file, args.output_file)
        print(json.dumps({
            "status": "dumped",
            "output": args.output_file,
            "fields": len(result.get("fields") or []),
            "portal_fingerprints": result.get("portal_fingerprints") or [],
        }, sort_keys=True))
    elif args.command == "fill":
        output = run_fill(
            args.job_file, args.plan_file, args.outdir, submit=args.submit,
            timeout=max(30, min(900, args.timeout)),
            authorization=args.authorization,
        )
        if args.result:
            _atomic_write(args.result, output)
        sys.stdout.write(output)
    else:
        result = build_confirmation_evidence(args.job_file, args.output_file)
        _atomic_write(args.evidence_file, json.dumps(result, indent=2, sort_keys=True))
        print(json.dumps({"status": "evidence_verified", "output": args.evidence_file}))


if __name__ == "__main__":
    main(sys.argv[1:])
