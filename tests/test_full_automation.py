"""Tests for full end-to-end automation: multi-step chaining, durable tools, preflight, and autopilot."""

from __future__ import annotations

import dataclasses
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from jobscan.agent import cli as agent_cli
from jobscan.agent import ledger
from jobscan.agent.config import AgentConfig, DurableSettings, load_config
from jobscan.agent.handlers import TaskContext
from jobscan.agent.handlers.apply import ApplyHandler, resolve_plan_values
from jobscan.apply import queue as apply_queue
from jobscan.apply import runner as apply_runner
from jobscan.apply.profile import Profile

ROOT = Path(__file__).resolve().parents[1]


def _durable(**overrides) -> DurableSettings:
    return dataclasses.replace(
        DurableSettings(),
        provider="opencode-go",
        model="deepseek-v4.1-flash",
        **overrides,
    )


def _config(tmp_path: Path, **overrides) -> AgentConfig:
    base = load_config()
    values = {
        "db_path": tmp_path / "agent.sqlite3",
        "scan_db": tmp_path / "jobscan.sqlite3",
        "apply_db": tmp_path / "applications.sqlite3",
        "dry_run": False,
        "runner": "pi-durable",
        "durable": _durable(
            db_path=tmp_path / "agent-durable.sqlite3",
            package_dir=base.durable.package_dir,
        ),
        "apply": dataclasses.replace(
            base.apply,
            enabled=True,
            mode="auto",
            submit=True,
            predump=False,
            tailor_resume=False,
            infer_vague_questions=True,
        ),
        "resume_builder": dataclasses.replace(
            base.resume_builder,
            output_dir=tmp_path / "resumes",
        ),
    }
    values.update(overrides)
    return dataclasses.replace(base, **values)


def _enqueue_test_job(db_path: Path, company: str = "Acme") -> dict:
    apply_queue.enqueue_jobs(
        [
            {
                "company": company,
                "title": "Graduate Software Engineer",
                "location": "Singapore",
                "url": "https://boards.greenhouse.io/acme/jobs/777",
                "apply_url": "https://boards.greenhouse.io/acme/jobs/777",
                "job_id": "acme-777",
            }
        ],
        db_path=str(db_path),
        validate_url=lambda url: None,
    )
    return apply_queue.list_jobs(db_path=str(db_path))[0]


def test_resolve_plan_values_normalizes_object_targets_and_expanded_computed():
    profile = Profile.load()
    plan = {
        "actions": [
            {
                "action": "fill",
                "target": {"selector": "input#first-name-input", "section": "Personal information"},
                "value_from": "profile.identity.first_name",
            },
            {
                "action": "fill",
                "target": "@label|Expected Annual Salary",
                "value_from": "computed.expected_annual_sgd",
            },
            {
                "action": "fill",
                "target": "@label|Why join us",
                "value_from": "computed.why_company",
            },
        ]
    }
    resolved = resolve_plan_values(
        plan,
        profile,
        profile.policy,
        job={"company": "Acme", "title": "Graduate Software Engineer"},
        description="Python React TypeScript",
    )
    assert resolved["actions"][0]["target"] == "input#first-name-input"
    assert resolved["actions"][0]["section"] == "Personal information"
    assert resolved["actions"][1]["value"] == "66000"
    assert "Acme" in resolved["actions"][2]["value"]

    # validate_plan must reject raw dict targets that bypassed normalization
    with pytest.raises(ValueError, match="must be a string"):
        apply_runner.validate_plan(
            {"actions": [{"action": "fill", "target": {"selector": "#x"}, "value": "ok"}]},
            Path("/tmp"),
            submit=False,
        )


def test_preflight_allows_negative_framed_work_auth_and_annual_salary(tmp_path, monkeypatch):
    policy = tmp_path / "policy.json"
    policy.write_text(
        json.dumps(
            {
                "full_auto_submit": True,
                "application_email": "srirajkavin@u.nus.edu",
                "salary_expectations": "5500",
            }
        ),
        encoding="utf-8",
    )
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"salary": {"expected_monthly_sgd": 5500}}), encoding="utf-8")
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"url": "https://careers.example.com/jobs/1"}), encoding="utf-8")

    monkeypatch.setattr(apply_runner, "POLICY_PATH", policy)
    monkeypatch.setattr(apply_runner, "PROFILE_PATH", profile)
    monkeypatch.setattr(apply_runner, "run_dump", lambda *a, **kw: {"fields": [], "portal_fingerprints": []})

    plan = {
        "actions": [
            {
                "action": "select",
                "target": "@label|Are you legally authorized to work in Singapore without visa sponsorship?",
                "value": "No",
            },
            {
                "action": "select",
                "target": "@label|Will you require work sponsorship?",
                "value": "Yes",
            },
            {
                "action": "fill",
                "target": "@label|Expected Annual Salary (SGD)",
                "value": "66000",
            },
        ]
    }
    apply_runner._deterministic_preflight(job, plan)

    # Invented annual salary is still rejected!
    bad = {
        "actions": [
            {"action": "fill", "target": "@label|Expected Annual Salary (SGD)", "value": "99999"}
        ]
    }
    with pytest.raises(ValueError, match="salary answer contradicts policy"):
        apply_runner._deterministic_preflight(job, bad)


def test_queue_confirmation_accepts_greenhouse_thanks_phrasing(tmp_path, monkeypatch):
    import hashlib
    import shutil
    import registry_cli

    db = tmp_path / "queue.sqlite3"
    monkeypatch.setattr(apply_queue.registry_cli, "validate_careers_url", lambda url: None)
    job = _enqueue_test_job(db)
    claimed = apply_queue.claim_next(db_path=db)
    apply_queue.mark_submitting(job["id"], claimed["claim_token"], db_path=db)

    run_dir = Path(registry_cli.make_run_dir())
    try:
        artifact = run_dir / "final.png"
        artifact.write_bytes(b"pngdata")
        evidence = {
            "kind": "confirmation_page",
            "job_id": job["source_job_id"],
            "final_url": job["url"],
            "confirmation_text": "Thanks for your application! Thank you for your interest.",
            "artifact_path": str(artifact),
            "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        }
        apply_queue.mark_submitted(job["id"], claimed["claim_token"], evidence, db_path=db)
        assert apply_queue.get_job(job["id"], db_path=db)["status"] == "submitted"
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def test_durable_tools_infer_answers_and_scope_enforcement(tmp_path):
    db = tmp_path / "applications.sqlite3"
    job = _enqueue_test_job(db)
    cfg = tmp_path / "agent.json"
    cfg.write_text(
        json.dumps(
            {
                "db_path": str(tmp_path / "agent.sqlite3"),
                "scan_db": str(tmp_path / "scan.sqlite3"),
                "apply_db": str(db),
                "runner": "pi-durable",
                "durable": {"provider": "opencode-go", "model": "deepseek-v4.1-flash"},
            }
        ),
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["JOBSCAN_AGENT_CONFIG"] = str(cfg)
    env["JOBSCAN_TASK_APPLICATION_ID"] = str(job["id"])

    # In-scope infer call succeeds and returns redacted value_from keys
    ok_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "jobscan.agent.durable_tools",
            "jobscan_infer_answers",
            json.dumps(
                {
                    "application_id": job["id"],
                    "questions": [
                        {
                            "label": "Will you require sponsorship?",
                            "type": "select",
                            "options": ["Yes", "No"],
                        }
                    ],
                }
            ),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr
    payload = json.loads(ok_proc.stdout)
    assert payload["ok"] is True
    assert payload["answers"][0]["matched_option"] == "Yes"
    assert payload["answers"][0]["value_from"].startswith("inferred.")

    # Cross-application resume_build call is blocked by scope enforcement
    blocked_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "jobscan.agent.durable_tools",
            "jobscan_resume_build",
            json.dumps({"application_id": job["id"] + 99}),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    assert blocked_proc.returncode == 0
    assert "outside this task's scope" in json.loads(blocked_proc.stdout)["error"]


def test_multistep_auto_chaining_and_autopilot_end_to_end(tmp_path, monkeypatch):
    """Verify full autonomous pipeline: step 0 advances -> auto-enqueues step 1 -> submits!"""
    # Fake node worker that emits a step-0 plan (more_steps=True) on step 0,
    # and a final step-1 plan (more_steps=False) on step 1!
    fake_node = tmp_path / "fake_node"
    fake_node.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "args = sys.argv[1:]\n"
        "manifest_path = args[args.index('--manifest') + 1]\n"
        "manifest = json.loads(open(manifest_path).read())\n"
        "prompt = open(manifest['prompt_path']).read()\n"
        "task_section = prompt.split('## Task input')[-1]\n"
        "if '\"step_index\": 0' in task_section:\n"
        "    out = {\n"
        "        'plan': {'actions': [\n"
        "            {'action': 'fill', 'target': '@label|First Name', 'value_from': 'profile.identity.first_name'},\n"
        "            {'action': 'click', 'target': '@button|Next'},\n"
        "            {'action': 'textdump'},\n"
        "        ]},\n"
        "        'more_steps': True,\n"
        "        'needs_human': '',\n"
        "    }\n"
        "else:\n"
        "    out = {\n"
        "        'plan': {'actions': [\n"
        "            {'action': 'fill', 'target': '@label|Email', 'value_from': 'policy.application_email'},\n"
        "            {'action': 'textdump'},\n"
        "        ]},\n"
        "        'more_steps': False,\n"
        "        'needs_human': '',\n"
        "    }\n"
        "print(json.dumps({'ok': True, 'session_id': 'conv-multi-1', 'final_text': json.dumps(out), 'cost': 0.01, 'input_tokens': 10, 'output_tokens': 5, 'reports': []}))\n",
        encoding="utf-8",
    )
    fake_node.chmod(fake_node.stat().st_mode | stat.S_IXUSR)

    apply_db = tmp_path / "applications.sqlite3"
    job = _enqueue_test_job(apply_db, company="MultiStepCo")
    cfg_path = tmp_path / "agent.json"
    cfg_path.write_text(
        json.dumps(
            {
                "db_path": str(tmp_path / "agent.sqlite3"),
                "scan_db": str(tmp_path / "scan.sqlite3"),
                "apply_db": str(apply_db),
                "runner": "pi-durable",
                "durable": {
                    "provider": "opencode-go",
                    "model": "deepseek-v4.1-flash",
                    "node_bin": str(fake_node),
                    "db_path": str(tmp_path / "durable.sqlite3"),
                },
                "apply": {
                    "enabled": True,
                    "mode": "auto",
                    "submit": True,
                    "predump": False,
                    "tailor_resume": False,
                    "max_steps": 5,
                },
            }
        ),
        encoding="utf-8",
    )

    dump_calls = {"n": 0}
    fill_calls = []

    def fake_dump(job_file, output_file, timeout=100, storage_state=None):
        dump_calls["n"] += 1
        snap = {
            "url": f"https://boards.greenhouse.io/acme/jobs/777?step={dump_calls['n']}",
            "title": f"Step {dump_calls['n']}",
            "fields": [{"label": f"Field {dump_calls['n']}", "type": "text", "req": False}],
            "body_snippet": f"Page {dump_calls['n']}",
        }
        Path(output_file).write_text(json.dumps(snap), encoding="utf-8")
        return snap

    def fake_fill(job_file, plan_file, outdir, submit=False, timeout=180, authorization=None, **kw):
        fill_calls.append({"submit": submit, "storage": os.environ.get("JOBFORM_STORAGE", "")})
        return '{"status":"done","submitted":true,"final_url":"https://boards.greenhouse.io/acme/jobs/777","log":[]}'

    monkeypatch.setattr(apply_runner, "run_dump", fake_dump)
    monkeypatch.setattr(apply_runner, "run_fill", fake_fill)
    monkeypatch.setattr(apply_runner, "_deterministic_preflight", lambda job_file, plan: {})
    monkeypatch.setattr(
        apply_runner,
        "build_confirmation_evidence",
        lambda job_file, output_file: {
            "kind": "confirmation_page",
            "job_id": "acme-777",
            "final_url": "https://boards.greenhouse.io/acme/jobs/777",
            "confirmation_text": "Thanks for your application!",
            "artifact_path": "/tmp/fake.png",
            "artifact_sha256": "0" * 64,
        },
    )
    submitted_rows = []
    monkeypatch.setattr(
        apply_queue,
        "mark_submitted",
        lambda job_id, token, evidence, **kw: submitted_rows.append(job_id),
    )

    rc = agent_cli.main(
        [
            "--config",
            str(cfg_path),
            "autopilot",
            "--id",
            str(job["id"]),
            "--auto-submit",
            "--skip-intake",
            "--max-rounds",
            "4",
            "--json",
        ]
    )
    assert rc == 0
    # Step 0 ran non-submit fill with storage state, Step 1 ran submit fill with the SAME storage state!
    assert len(fill_calls) == 2
    assert fill_calls[0]["submit"] is False
    assert fill_calls[1]["submit"] is True
    assert fill_calls[0]["storage"] and fill_calls[0]["storage"] == fill_calls[1]["storage"]
    assert submitted_rows == [job["id"]]


def test_multistep_loop_guard_stops_when_page_digest_unchanged(tmp_path, monkeypatch):
    config = _config(tmp_path)
    job = _enqueue_test_job(config.apply_db)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    same_snap = {"url": "https://boards.greenhouse.io/acme/jobs/777", "title": "Step 0", "fields": [], "body_snippet": "same"}
    from jobscan.agent.handlers.apply import _snapshot_digest

    digest = _snapshot_digest(same_snap)
    ledger.enqueue(
        conn,
        "apply",
        f"apply:{job['id']}",
        {"application_id": job["id"], "step_index": 0, "previous_page_digest": digest},
    )
    claimed = ledger.claim_next(conn, "test", lease_seconds=120)
    ctx = TaskContext(
        config=config,
        conn=conn,
        task=claimed,
        run_dir=tmp_path / "run",
        lease_token=str(claimed["lease_token"]),
    )
    ctx.run_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(apply_runner, "run_fill", lambda *a, **kw: "{}")
    monkeypatch.setattr(apply_runner, "run_dump", lambda *a, **kw: same_snap)

    class Run:
        ok = True
        session_id = "conv-loop"
        final_text = json.dumps(
            {
                "plan": {"actions": [{"action": "click", "target": "@button|Next"}, {"action": "textdump"}]},
                "more_steps": True,
                "needs_human": "",
            }
        )
        text = ""

    try:
        res = ApplyHandler().apply(ctx, Run())
        assert res["status"] == "needs_review"
        assert "did not advance" in res["reason"]
    finally:
        conn.close()
