"""Tests for the pi-durable runner path: config, adapter, tool bridge, repair.

Everything model-shaped here is faked (a fake ``node`` worker printing a canned
result envelope), exactly like the opencode tests fake the opencode binary.
The queue-side repair test uses the real SQLite queue and the real run-dir
anchoring, because that is the boundary that must not regress.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

import registry_cli
from jobscan.agent import cli as agent_cli
from jobscan.agent import durable_adapter, ledger
from jobscan.agent.config import AgentConfig, ConfigError, DurableSettings, load_config
from jobscan.agent.handlers import TaskContext
from jobscan.agent.handlers.apply import ApplyHandler
from jobscan.apply import queue as apply_queue


def _durable(**overrides) -> DurableSettings:
    return dataclasses.replace(
        DurableSettings(),
        provider="opencode-go",
        model="claude-haiku-5-5",
        **overrides,
    )


def _config(tmp_path: Path, **overrides) -> AgentConfig:
    base = load_config()
    values = {
        "db_path": tmp_path / "agent.sqlite3",
        "scan_db": tmp_path / "jobscan.sqlite3",
        "apply_db": tmp_path / "applications.sqlite3",
        "dry_run": False,
        "runner": "opencode",
        "durable": _durable(
            db_path=tmp_path / "agent-durable.sqlite3",
            package_dir=base.durable.package_dir,
        ),
        "apply": dataclasses.replace(
            base.apply, enabled=True, mode="review", submit=False, predump=False
        ),
    }
    values.update(overrides)
    return dataclasses.replace(base, **values)


def _fake_node_worker(tmp_path: Path) -> Path:
    """A stand-in for `node worker.mjs`.

    It reads the turn's behavior from the run dir's fake-worker-behavior.json,
    so each test controls its own result envelope.
    """
    script = tmp_path / "fake_node"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys, time\n"
        "\n"
        'args = sys.argv[1:]\n'
        'manifest_path = None\n'
        "for i, a in enumerate(args):\n"
        '    if a == "--manifest":\n'
        "        manifest_path = args[i + 1]\n"
        'assert manifest_path, "worker requires --manifest"\n'
        "manifest = json.loads(open(manifest_path).read())\n"
        'behavior = json.loads(open(manifest["run_dir"] + "/fake-worker-behavior.json").read())\n'
        'if behavior.get("sleep"):\n'
        '    time.sleep(behavior["sleep"])\n'
        'print(json.dumps(behavior["result"]))\n',
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def _behavior(run_dir: Path, result: dict, sleep: float = 0) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "fake-worker-behavior.json").write_text(
        json.dumps({"result": result, "sleep": sleep}), encoding="utf-8"
    )


def _apply_job(config_or_db, company: str = "Acme") -> dict:
    db = (
        str(config_or_db.apply_db)
        if hasattr(config_or_db, "apply_db")
        else str(config_or_db)
    )
    apply_queue.enqueue_jobs(
        [
            {
                "company": company,
                "title": "Graduate Software Engineer",
                "location": "Singapore",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
                "apply_url": "https://job-boards.greenhouse.io/acme/jobs/1",
                "job_id": "acme-1",
            }
        ],
        db_path=db,
        validate_url=lambda url: None,
    )
    return apply_queue.list_jobs(db_path=db)[0]


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------


def test_agent_config_defaults_runner_to_opencode():
    assert AgentConfig().runner == "opencode"


def test_config_rejects_unknown_runner(tmp_path):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps({"runner": "bogus"}), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_config_pi_durable_runner_requires_provider_and_model(tmp_path):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps({"runner": "pi-durable"}), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)

    path.write_text(
        json.dumps(
            {
                "runner": "pi-durable",
                "durable": {"provider": "opencode-go", "model": "claude-haiku-5-5"},
            }
        ),
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.runner == "pi-durable"
    assert config.durable.provider == "opencode-go"
    assert config.durable.model == "claude-haiku-5-5"
    assert config.durable.db_path.is_absolute()


def test_public_config_carries_no_secrets_only_names():
    payload = load_config().public()
    assert "durable" in payload
    assert "api_key" not in json.dumps(payload)


# --------------------------------------------------------------------------
# Env file loading (secrets stay in the environment, never in config files)
# --------------------------------------------------------------------------


def test_env_file_applies_new_keys_and_never_overrides(tmp_path, monkeypatch):
    from jobscan.agent.config import apply_env_file

    env_path = tmp_path / ".env"
    env_path.write_text(
        "# a comment\n"
        "JOBSCAN_TEST_NEW_KEY=from-file\n"
        'JOBSCAN_TEST_QUOTED="quoted value"\n'
        "JOBSCAN_TEST_EXISTING=from-file\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("JOBSCAN_TEST_EXISTING", "from-environment")
    try:
        applied = apply_env_file(env_path)
        assert "JOBSCAN_TEST_NEW_KEY" in applied
        assert os.environ["JOBSCAN_TEST_NEW_KEY"] == "from-file"
        assert os.environ["JOBSCAN_TEST_QUOTED"] == "quoted value"
        # A real environment always wins over the file.
        assert os.environ["JOBSCAN_TEST_EXISTING"] == "from-environment"
        assert "JOBSCAN_TEST_EXISTING" not in applied
        # Only key names are returned, never values.
        assert "from-file" not in json.dumps(applied)
    finally:
        for key in ("JOBSCAN_TEST_NEW_KEY", "JOBSCAN_TEST_QUOTED"):
            monkeypatch.delenv(key, raising=False)


def test_env_file_is_optional_and_unreadable_paths_are_silent(tmp_path):
    from jobscan.agent.config import apply_env_file

    assert apply_env_file(tmp_path / "missing.env") == []


# --------------------------------------------------------------------------
# Durable adapter
# --------------------------------------------------------------------------


def test_durable_adapter_maps_worker_result_and_manifest(tmp_path):
    plan = {
        "plan": {"actions": [{"action": "textdump"}]},
        "answers": [],
        "needs_human": "",
    }
    node = _fake_node_worker(tmp_path)
    config = _config(tmp_path, runner="pi-durable", durable=_durable(node_bin=str(node)))
    run_dir = tmp_path / "run"
    _behavior(
        run_dir,
        {
            "ok": True,
            "session_id": "conv-1",
            "final_text": json.dumps(plan),
            "cost": 0.02,
            "input_tokens": 7,
            "output_tokens": 3,
            "reports": [],
        },
    )

    run = durable_adapter.run_prompt(
        "prepare this application",
        config=config,
        agent="jobscan-apply",
        run_dir=run_dir,
        payload={"application_id": 5, "turn": 2},
        task_id=11,
        kind="apply",
    )
    assert run.ok, run.error
    assert run.session_id == "conv-1"
    assert run.dry_run is False
    assert json.loads(run.final_text) == plan
    assert run.cost == 0.02
    assert run.input_tokens == 7

    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["request_id"] == "task:11:t2"
    assert manifest["conversation_id"] == ""
    assert manifest["tool_env"]["JOBSCAN_TASK_APPLICATION_ID"] == "5"
    assert manifest["model"]["provider"] == "opencode-go"
    assert manifest["model"]["model_id"] == "claude-haiku-5-5"
    assert (run_dir / "prompt.txt").read_text() == "prepare this application"


def test_durable_adapter_manifest_pins_browse_origins_from_the_queue_row(tmp_path):
    node = _fake_node_worker(tmp_path)
    config = _config(tmp_path, runner="pi-durable", durable=_durable(node_bin=str(node)))
    job = _apply_job(config)
    run_dir = tmp_path / "run"
    _behavior(run_dir, {"ok": True, "session_id": "c", "final_text": "{}"})
    run = durable_adapter.run_prompt(
        "prompt",
        config=config,
        agent="jobscan-apply",
        run_dir=run_dir,
        payload={"application_id": job["id"]},
        task_id=1,
        kind="apply",
    )
    assert run.ok, run.error
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["browse"]["pinned"] is True
    assert sorted(manifest["browse"]["allowed_origins"]) == [
        "https://boards.greenhouse.io",
        "https://job-boards.greenhouse.io",
    ]
    assert manifest["browse"]["session"] == f"jobscan-apply-{job['id']}"


def test_durable_adapter_fails_closed_without_node(tmp_path):
    config = _config(
        tmp_path,
        runner="pi-durable",
        durable=_durable(node_bin=str(tmp_path / "missing-node")),
    )
    run = durable_adapter.run_prompt(
        "prompt", config=config, agent="jobscan-apply", run_dir=tmp_path / "run"
    )
    assert not run.ok
    assert "node binary not found" in run.error


def test_durable_adapter_timeout_kills_worker(tmp_path):
    node = _fake_node_worker(tmp_path)
    config = _config(tmp_path, runner="pi-durable", durable=_durable(node_bin=str(node)))
    run_dir = tmp_path / "run"
    _behavior(run_dir, {"ok": True}, sleep=30)
    run = durable_adapter.run_prompt(
        "prompt", config=config, agent="jobscan-apply", run_dir=run_dir, timeout=1
    )
    assert not run.ok
    assert "timed out" in run.error


def test_durable_adapter_requires_model_configuration(tmp_path):
    config = _config(
        tmp_path,
        runner="pi-durable",
        durable=dataclasses.replace(DurableSettings(), provider="", model="", node_bin="node"),
    )
    run = durable_adapter.run_prompt(
        "prompt", config=config, agent="jobscan-apply", run_dir=tmp_path / "run"
    )
    assert not run.ok
    assert "durable.model" in run.error or "durable.provider" in run.error


def test_durable_adapter_dry_run_writes_manifest_without_a_model(tmp_path):
    config = _config(
        tmp_path, runner="pi-durable", durable=_durable(node_bin="node"), dry_run=True
    )
    run = durable_adapter.run_prompt(
        "prompt", config=config, agent="jobscan-apply", run_dir=tmp_path / "run", task_id=3
    )
    assert run.ok and run.dry_run
    manifest = json.loads(((tmp_path / "run") / "manifest.json").read_text())
    assert manifest["request_id"] == "task:3:t1"


# --------------------------------------------------------------------------
# Full worker turn through the durable runner
# --------------------------------------------------------------------------


def test_worker_completes_apply_task_through_durable_runner(tmp_path):
    from jobscan.agent.worker import run_task

    plan = {
        "plan": {
            "actions": [
                {
                    "action": "fill",
                    "target": "@label|First name",
                    "value_from": "profile.identity.first_name",
                },
                {"action": "textdump"},
            ]
        },
        "answers": [],
        "needs_human": "",
    }
    node = _fake_node_worker(tmp_path)
    config = _config(tmp_path, runner="pi-durable", durable=_durable(node_bin=str(node)))
    job = _apply_job(config)

    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    ledger.enqueue(conn, "apply", f"apply:{job['id']}", {"application_id": job["id"], "mode": "review"})
    claimed = ledger.claim_next(conn, "test", lease_seconds=120)
    # The worker creates its own run dir next to the ledger DB; the fake node
    # reads its behavior from there.
    worker_run_dir = (
        config.db_path.parent / "agent" / "runs" / f"task-{claimed['id']}-attempt-1-run1"
    )
    _behavior(
        worker_run_dir,
        {
            "ok": True,
            "session_id": "conv-9",
            "final_text": json.dumps(plan),
            "cost": 0.01,
            "input_tokens": 4,
            "output_tokens": 2,
            "reports": [],
        },
    )
    try:
        result_payload = run_task(
            int(claimed["id"]), str(claimed["lease_token"]), config, worker_id="test"
        )
        assert result_payload["status"] == "succeeded", result_payload
        assert result_payload["result"]["status"] == "needs_review"
        stored = apply_queue.get_job(job["id"], db_path=str(config.apply_db))
        assert stored["status"] == "needs_review"
        row = ledger.get_task(conn, int(claimed["id"]))
        assert row["status"] == "succeeded"
        assert row["session_id"] == "conv-9"
        runs = ledger.task_runs(conn, int(claimed["id"]))
        assert runs and runs[0]["cost"] == 0.01
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Task-scoped tool bridge (one Python process per durable tool call)
# --------------------------------------------------------------------------


def _durable_tools(tool: str, arguments: str, env_extra: dict | None = None):
    env = os.environ.copy()
    env["JOBSCAN_AGENT_CONFIG"] = str(ROOT / "config" / "agent.json")
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, "-m", "jobscan.agent.durable_tools", tool, arguments],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=False,
    )


def test_durable_tools_reject_unknown_tool():
    done = _durable_tools("jobscan_submit", "{}")
    assert done.returncode == 2
    assert "unknown tool" in json.loads(done.stdout)["error"]


def test_durable_tools_policy_summary_is_read_only_json():
    done = _durable_tools("jobscan_policy_summary", "{}")
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["ok"] is True
    assert "work_authorization" in payload


def test_durable_tools_plan_validate_accepts_a_serialised_plan():
    plan = {
        "actions": [
            {
                "action": "fill",
                "target": "@label|First name",
                "value_from": "profile.identity.first_name",
            },
            {"action": "textdump"},
        ]
    }
    # Some models serialise the plan argument to a JSON string; the first live
    # review turn could not self-validate until the bridge accepted this.
    done = _durable_tools(
        "jobscan_plan_validate",
        json.dumps({"application_id": 1, "plan": json.dumps(plan)}),
    )
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["ok"] is True, payload
    assert payload["actions"] == 2


def test_durable_tools_enforce_application_scope_in_code():
    done = _durable_tools(
        "jobscan_application_get",
        json.dumps({"application_id": 6}),
        env_extra={"JOBSCAN_TASK_APPLICATION_ID": "5"},
    )
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["ok"] is False
    assert "outside this task's scope" in payload["error"]


# --------------------------------------------------------------------------
# Step contract
# --------------------------------------------------------------------------


def _apply_task_context(config, tmp_path, job, payload=None):
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    ledger.enqueue(conn, "apply", f"apply:{job['id']}", payload or {"application_id": job["id"]})
    claimed = ledger.claim_next(conn, "test", lease_seconds=120)
    ctx = TaskContext(
        config=config,
        conn=conn,
        task=claimed,
        run_dir=tmp_path / "run",
        run_id=0,
        lease_token=str(claimed["lease_token"]),
    )
    ctx.run_dir.mkdir(parents=True, exist_ok=True)
    return ctx, conn


def test_apply_prepare_includes_step_index_and_contract(tmp_path):
    config = _config(tmp_path)
    job = _apply_job(config)
    ctx, conn = _apply_task_context(
        config, tmp_path, job, {"application_id": job["id"], "step_index": 2}
    )
    try:
        prepared = ApplyHandler().prepare(ctx)
        assert '"step_index": 2' in prepared.prompt
        assert '"more_steps"' in prepared.prompt
        assert '"page_digest"' in prepared.prompt
    finally:
        conn.close()


def test_apply_handler_records_steps_artifact(tmp_path):
    config = _config(tmp_path)
    job = _apply_job(config)
    ctx, conn = _apply_task_context(config, tmp_path, job)

    class Run:
        ok = True
        final_text = json.dumps(
            {
                "plan": {"actions": [{"action": "textdump"}]},
                "needs_human": "",
                "steps": [{"step_index": 0, "page_digest": "abc", "status": "seen"}],
                "more_steps": True,
            }
        )
        text = ""

    try:
        result = ApplyHandler().apply(ctx, Run())
        assert result["status"] == "needs_review"
        assert result["more_steps"] is True
        steps = json.loads((ctx.run_dir / "steps.json").read_text())
        assert steps[0]["page_digest"] == "abc"
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Crash repair: submitted-but-unrecorded receipt
# --------------------------------------------------------------------------


def _crashed_row(db, monkeypatch):
    monkeypatch.setattr(apply_queue.registry_cli, "validate_careers_url", lambda url: None)
    apply_queue.enqueue_jobs(
        [
            {
                "company": "GovTech",
                "title": "Graduate Software Engineer",
                "location": "Singapore",
                "url": "https://jobs.careers.gov.sg/jobs/greenhouse/4005356201",
                "job_id": "greenhouse:govtech:4005356201",
            }
        ],
        db_path=db,
        validate_url=lambda url: None,
    )
    row = apply_queue.list_jobs(db_path=db)[0]
    claimed = apply_queue.claim_next(db_path=db)
    assert claimed["id"] == row["id"]
    apply_queue.mark_submitting(row["id"], claimed["claim_token"], db_path=db)
    # Stale recovery after the worker died mid-submit: blocked, token cleared,
    # but the boundary marker (submission_started_at) survives.
    import sqlite3

    conn = sqlite3.connect(db)
    conn.execute(
        """UPDATE applications SET status='blocked', claim_token=NULL, claimed_at=NULL,
           last_error='submission outcome uncertain after stale worker; verify receipt before requeue'
           WHERE id=?""",
        (row["id"],),
    )
    conn.commit()
    conn.close()
    return row


def _evidence(row, artifact: Path) -> dict:
    return {
        "kind": "confirmation_page",
        "job_id": row["source_job_id"],
        "final_url": row["url"],
        "confirmation_text": "Thank you, your application was received",
        "artifact_path": str(artifact),
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
    }


def test_confirm_recorded_submission_completes_a_crashed_boundary(tmp_path, monkeypatch):
    db = tmp_path / "queue.sqlite3"
    row = _crashed_row(db, monkeypatch)
    run_dir = Path(registry_cli.make_run_dir())
    try:
        artifact = run_dir / "final.png"
        artifact.write_bytes(b"receipt")
        result = apply_queue.confirm_recorded_submission(
            row["id"], _evidence(row, artifact), db_path=db
        )
        assert result["status"] == "submitted"
        stored = apply_queue.list_jobs(db_path=db)[0]
        assert stored["status"] == "submitted"
        assert stored["submitted_at"]
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def test_confirm_recorded_submission_rejects_tampered_evidence(tmp_path, monkeypatch):
    db = tmp_path / "queue.sqlite3"
    row = _crashed_row(db, monkeypatch)
    run_dir = Path(registry_cli.make_run_dir())
    try:
        artifact = run_dir / "final.png"
        artifact.write_bytes(b"receipt")
        evidence = _evidence(row, artifact)
        artifact.write_bytes(b"tampered")
        with pytest.raises(ValueError):
            apply_queue.confirm_recorded_submission(row["id"], evidence, db_path=db)
        assert apply_queue.list_jobs(db_path=db)[0]["status"] == "blocked"
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def test_confirm_recorded_submission_requires_a_crossed_boundary(tmp_path):
    db = tmp_path / "queue.sqlite3"
    apply_queue.enqueue_jobs(
        [
            {
                "company": "GovTech",
                "title": "Graduate Software Engineer",
                "location": "Singapore",
                "url": "https://jobs.careers.gov.sg/jobs/greenhouse/4005356201",
                "job_id": "greenhouse:govtech:4005356201",
            }
        ],
        db_path=db,
        validate_url=lambda url: None,
    )
    row = apply_queue.list_jobs(db_path=db)[0]
    with pytest.raises(ValueError):
        apply_queue.confirm_recorded_submission(
            row["id"], {"kind": "confirmation_page"}, db_path=db
        )


def test_verify_receipt_cli_completes_from_stored_evidence(tmp_path, monkeypatch):
    db = tmp_path / "queue.sqlite3"
    row = _crashed_row(db, monkeypatch)
    config_path = tmp_path / "agent.json"
    config_path.write_text(
        json.dumps(
            {
                "db_path": str(tmp_path / "agent.sqlite3"),
                "scan_db": str(tmp_path / "scan.sqlite3"),
                "apply_db": str(db),
            }
        ),
        encoding="utf-8",
    )
    run_dir = Path(registry_cli.make_run_dir())
    try:
        artifact = run_dir / "final.png"
        artifact.write_bytes(b"receipt")
        evidence_path = tmp_path / "confirmation.json"
        evidence_path.write_text(json.dumps(_evidence(row, artifact)), encoding="utf-8")
        exit_code = agent_cli.main(
            [
                "--config",
                str(config_path),
                "verify-receipt",
                str(row["id"]),
                "--evidence",
                str(evidence_path),
            ]
        )
        assert exit_code == 0
        assert apply_queue.list_jobs(db_path=db)[0]["status"] == "submitted"
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


# --------------------------------------------------------------------------
# approve-plan (assisted mode)
# --------------------------------------------------------------------------


def _reviewed_plan(tmp_path: Path, actions=None) -> Path:
    plan = {
        "actions": actions
        or [
            {"action": "fill", "target": "@label|Email", "value": "srirajkavin@u.nus.edu"},
            {"action": "textdump"},
        ]
    }
    path = tmp_path / "plan.final.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


def _fake_engine(monkeypatch, *, submit_capture=None):
    if submit_capture is None:
        submit_capture = []
    from jobscan.apply import queue as apply_queue
    from jobscan.apply import runner as apply_runner

    monkeypatch.setattr(apply_runner, "_deterministic_preflight", lambda job_file, plan: {})
    monkeypatch.setattr(
        apply_runner,
        "run_fill",
        lambda job_file, plan_file, outdir, submit=False, timeout=180, authorization=None: (
            submit_capture.append(submit),
            '{"status":"done","submitted":true,"final_url":"https://boards.greenhouse.io/acme/jobs/1","log":[]}',
        )[1],
    )
    monkeypatch.setattr(
        apply_runner,
        "build_confirmation_evidence",
        lambda job_file, output_file: {
            "kind": "confirmation_page",
            "job_id": "acme-1",
            "final_url": "https://boards.greenhouse.io/acme/jobs/1",
            "confirmation_text": "Thank you, your application was received",
            "artifact_path": "/nonexistent/final.png",
            "artifact_sha256": "0" * 64,
        },
    )
    captured = {}
    monkeypatch.setattr(
        apply_queue,
        "mark_submitted",
        lambda job_id, token, evidence, **kwargs: captured.update(
            {"job_id": job_id, "token": token, "evidence": evidence}
        ),
    )
    return captured


def test_approve_plan_dry_fill_is_a_preview_and_touches_no_queue_state(tmp_path, monkeypatch):
    from jobscan.agent import approve

    config = _config(tmp_path)
    job = _apply_job(config)
    plan_path = _reviewed_plan(tmp_path)
    submit_seen = []
    _fake_engine(monkeypatch, submit_capture=submit_seen)

    result = approve.execute_approved_plan(config, job["id"], plan_path=str(plan_path))
    assert result["ok"] is True, result
    assert result["status"] == "filled_preview"
    assert submit_seen == [False]
    row = apply_queue.get_job(job["id"], db_path=str(config.apply_db))
    assert row["status"] == "pending"  # untouched by the preview
    outdir = Path(result["outdir"])
    assert (outdir / "plan.approved.json").is_file()
    assert (outdir / "engine-output.jsonl").is_file()
    conn = ledger.connect(config.db_path)
    try:
        rows = conn.execute(
            "SELECT kind FROM events WHERE kind='operator.approve_plan'"
        ).fetchall()
        assert rows, "audit event missing"
    finally:
        conn.close()


def test_approve_plan_submit_files_through_the_full_gates(tmp_path, monkeypatch):
    from jobscan.agent import approve

    config = _config(tmp_path)
    job = _apply_job(config)
    # Simulate the reviewed state: claimed, then handed back for review.
    claimed = apply_queue.claim_next(db_path=str(config.apply_db))
    assert claimed["id"] == job["id"]
    apply_queue.mark_needs_review(
        job["id"], claimed["claim_token"], "agent plan prepared for review",
        db_path=str(config.apply_db),
    )
    plan_path = _reviewed_plan(tmp_path)
    captured = _fake_engine(monkeypatch)

    result = approve.execute_approved_plan(
        config, job["id"], plan_path=str(plan_path), submit=True
    )
    assert result["ok"] is True, result
    assert result["status"] == "submitted"
    assert captured["job_id"] == job["id"]
    assert captured["token"]
    approved = json.loads((Path(result["outdir"]) / "plan.approved.json").read_text())
    assert [step["action"] for step in approved["actions"]][-2:] == ["click", "textdump"]
    row = apply_queue.get_job(job["id"], db_path=str(config.apply_db))
    # mark_submitted is mocked above, so the row rests at the real boundary the
    # authorization step set; the claimed->submitted transition itself is
    # covered by the queue suite against the real mark_submitted.
    assert row["submission_started_at"] is not None
    assert row["attempts"] == 2  # review claim + operator submit claim


def test_append_submit_places_the_gate_click_before_a_code_confirm(tmp_path):
    """Greenhouse two-stage shape: click reveals the code gate, verify_code
    confirms the filing. The deterministic click must precede the fetch."""
    from jobscan.agent.handlers import apply as apply_handler

    plan = {"actions": [
        {"action": "fill", "target": "@label|First Name", "value": "Kavin"},
        {"action": "verify_code", "field": "@label|Security code",
         "confirm": "@button|Submit application",
         "gmail_query": "newer_than:15m greenhouse"},
        {"action": "textdump"},
    ]}

    class Portal:
        submit_labels = ("Submit application",)

    resolved = apply_handler._append_submit(plan, Portal())
    kinds = [step["action"] for step in resolved["actions"]]
    assert kinds == ["fill", "click", "verify_code", "textdump"]

    # Without a code gate the deterministic shape is unchanged.
    plain = apply_handler._append_submit({"actions": [{"action": "fill", "target": "x", "value": "y"}]}, Portal())
    assert [step["action"] for step in plain["actions"]] == ["fill", "click", "textdump"]


def test_approve_plan_submit_resets_an_exhausted_attempt_budget(tmp_path, monkeypatch):
    from jobscan.agent import approve

    config = _config(tmp_path)
    job = _apply_job(config)
    # Three review claims exhausted the auto attempt cap.  The operator's
    # explicit submission is the human decision that cap defers to, so the
    # budget resets under audit instead of the claim being refused.
    for round_no in range(3):
        claimed = apply_queue.claim_next(db_path=str(config.apply_db))
        assert claimed["id"] == job["id"]
        apply_queue.mark_needs_review(
            job["id"], claimed["claim_token"], f"review round {round_no}",
            db_path=str(config.apply_db),
        )
        apply_queue.requeue_review(job["id"], db_path=str(config.apply_db))
    row = apply_queue.get_job(job["id"], db_path=str(config.apply_db))
    assert row["attempts"] == 3
    assert row["status"] == "pending"

    plan_path = _reviewed_plan(tmp_path)
    captured = _fake_engine(monkeypatch)

    result = approve.execute_approved_plan(
        config, job["id"], plan_path=str(plan_path), submit=True
    )
    assert result["ok"] is True, result
    assert result["status"] == "submitted"
    assert captured["job_id"] == job["id"]
    row = apply_queue.get_job(job["id"], db_path=str(config.apply_db))
    assert row["submission_started_at"] is not None
    # 3 -> reset to 0 -> the operator claim itself: the row's own history
    # proves the budget fired instead of the claim being refused.
    assert row["attempts"] == 1


def test_approve_plan_submit_refuses_a_previously_crossed_boundary(tmp_path, monkeypatch):
    from jobscan.agent import approve

    config = _config(tmp_path)
    job = _apply_job(config)
    claimed = apply_queue.claim_next(db_path=str(config.apply_db))
    apply_queue.mark_submitting(job["id"], claimed["claim_token"], db_path=str(config.apply_db))
    apply_queue.mark_needs_review(
        job["id"], claimed["claim_token"], "submit outcome uncertain",
        db_path=str(config.apply_db),
    )
    _fake_engine(monkeypatch)
    plan_path = _reviewed_plan(tmp_path)

    result = approve.execute_approved_plan(
        config, job["id"], plan_path=str(plan_path), submit=True
    )
    assert result["ok"] is False
    assert "verify the receipt" in result["error"]
    row = apply_queue.get_job(job["id"], db_path=str(config.apply_db))
    assert row["attempts"] == 1  # no new claim


def test_approve_plan_strips_smuggled_submit_actions(tmp_path, monkeypatch):
    from jobscan.agent import approve

    config = _config(tmp_path)
    job = _apply_job(config)
    plan_path = _reviewed_plan(
        tmp_path,
        actions=[
            {"action": "fill", "target": "@label|Email", "value": "srirajkavin@u.nus.edu"},
            {"action": "click", "target": "@button|Submit application"},
            {"action": "textdump"},
        ],
    )
    submit_seen = []
    _fake_engine(monkeypatch, submit_capture=submit_seen)

    result = approve.execute_approved_plan(config, job["id"], plan_path=str(plan_path))
    assert result["ok"] is True
    approved = json.loads((Path(result["outdir"]) / "plan.approved.json").read_text())
    assert not any(
        step.get("action") == "click" and "Submit" in str(step.get("target"))
        for step in approved["actions"]
    )


def test_approve_plan_rejects_missing_or_invalid_plans(tmp_path, monkeypatch):
    from jobscan.agent import approve

    config = _config(tmp_path)
    job = _apply_job(config)
    _fake_engine(monkeypatch)

    no_plan = approve.execute_approved_plan(config, job["id"])
    assert no_plan["ok"] is False and "no reviewed plan" in no_plan["error"]

    missing = approve.execute_approved_plan(config, job["id"], plan_path=str(tmp_path / "nope.json"))
    assert missing["ok"] is False and "not found" in missing["error"]

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    invalid = approve.execute_approved_plan(config, job["id"], plan_path=str(bad))
    assert invalid["ok"] is False and "not valid JSON" in invalid["error"]


def test_approve_plan_cli_dry_run_end_to_end(tmp_path, monkeypatch, capsys):
    config = _config(tmp_path)
    job = _apply_job(config)
    plan_path = _reviewed_plan(tmp_path)
    submit_seen = []
    _fake_engine(monkeypatch, submit_capture=submit_seen)

    # The ad-hoc CLI run loads the repo's default agent config, whose apply db
    # is the same file this test enqueued the job into.
    exit_code = agent_cli.main(
        [
            "approve-plan",
            str(job["id"]),
            "--plan",
            str(plan_path),
        ]
    )
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True


# --------------------------------------------------------------------------
# Step/turn enqueue semantics
# --------------------------------------------------------------------------


def _apply_config_file(tmp_path: Path, db: Path) -> Path:
    path = tmp_path / "agent.json"
    path.write_text(
        json.dumps(
            {
                "db_path": str(tmp_path / "agent.sqlite3"),
                "scan_db": str(tmp_path / "scan.sqlite3"),
                "apply_db": str(db),
                "apply": {"enabled": True, "mode": "review", "submit": False},
            }
        ),
        encoding="utf-8",
    )
    return path


def test_enqueue_apply_step_key_and_turn_bump(tmp_path, capsys):
    db = tmp_path / "queue.sqlite3"
    config_path = _apply_config_file(tmp_path, db)
    apply_queue.enqueue_jobs(
        [
            {
                "company": "Acme",
                "title": "Graduate Software Engineer",
                "location": "Singapore",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
                "job_id": "acme-1",
            }
        ],
        db_path=db,
        validate_url=lambda url: None,
    )
    job = apply_queue.list_jobs(db_path=db)[0]

    assert (
        agent_cli.main(
            ["--config", str(config_path), "enqueue-apply", "--id", str(job["id"]), "--step", "2"]
        )
        == 0
    )
    capsys.readouterr()
    conn = ledger.connect(tmp_path / "agent.sqlite3")
    ledger.init_schema(conn)
    try:
        task = ledger.get_task_by_key(conn, "apply", f"apply:{job['id']}:s2")
        assert task is not None
        assert task["payload"]["step_index"] == 2
        assert task["payload"]["turn"] == 1

        # Terminal + needs_review result: an operator requeue bumps the turn so
        # the durable conversation cannot answer the new turn with the old one.
        claimed = ledger.claim_next(conn, "test", lease_seconds=60)
        ledger.finish(
            conn, claimed["id"], claimed["lease_token"], "succeeded", result={"status": "needs_review"}
        )
    finally:
        conn.close()

    assert (
        agent_cli.main(
            ["--config", str(config_path), "enqueue-apply", "--id", str(job["id"]), "--step", "2"]
        )
        == 0
    )
    capsys.readouterr()
    conn = ledger.connect(tmp_path / "agent.sqlite3")
    ledger.init_schema(conn)
    try:
        task = ledger.get_task_by_key(conn, "apply", f"apply:{job['id']}:s2")
        assert task["status"] == "queued"
        assert task["payload"]["turn"] == 2
        assert task["attempts"] == 0
    finally:
        conn.close()
