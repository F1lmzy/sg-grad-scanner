from __future__ import annotations

import dataclasses
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

from jobscan.agent import cli as agent_cli
from jobscan.agent import ledger, opencode
from jobscan.agent.config import AgentConfig, ConfigError, load_config
from jobscan.agent.handlers import TaskContext
from jobscan.agent.handlers.apply import (
    ApplyHandler,
    PlanError,
    _append_submit,
    _without_submit_actions,
    resolve_plan_values,
)
from jobscan.agent.handlers.search import SearchHandler
from jobscan.agent.opencode import OpenCodeRun, extract_json_object
from jobscan.apply import queue as apply_queue
from jobscan.apply import runner as apply_runner
from jobscan.apply.profile import Profile


def _config(tmp_path: Path, **overrides) -> AgentConfig:
    base = load_config()
    values = {
        "db_path": tmp_path / "agent.sqlite3",
        "scan_db": tmp_path / "jobscan.sqlite3",
        "apply_db": tmp_path / "applications.sqlite3",
        "dry_run": False,
        # These tests exercise the opencode adapter; the pi-durable path has its
        # own suite in test_durable_agent.py.
        "runner": "opencode",
        "apply": dataclasses.replace(
            base.apply, enabled=True, mode="review", submit=False, predump=False
        ),
        "search": dataclasses.replace(base.search, max_leads=3, max_proposals=3),
    }
    values.update(overrides)
    return dataclasses.replace(base, **values)


def _scan_db(path: Path) -> None:
    from jobscan import db as scan_db

    conn = scan_db.connect(path)
    scan_db.init_schema(conn)
    conn.close()


def _ctx(config: AgentConfig, tmp_path: Path, kind: str = "search", payload=None, task_id=1):
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    ledger.enqueue(
        conn, kind, f"test:{kind}:{task_id}", payload or {}, max_attempts=2
    )
    claimed = ledger.claim_next(conn, "test", lease_seconds=120)
    assert claimed is not None
    assert ledger.mark_running(conn, claimed["id"], claimed["lease_token"], lease_seconds=120)
    ctx = TaskContext(
        config=config,
        conn=conn,
        task=claimed,
        run_dir=tmp_path / "run",
        run_id=0,
        lease_token=claimed["lease_token"],
    )
    ctx.run_dir.mkdir(parents=True, exist_ok=True)
    return ctx, conn


def test_ledger_claim_finish_and_budget(tmp_path):
    conn = ledger.connect(tmp_path / "agent.sqlite3")
    ledger.init_schema(conn)
    task = ledger.enqueue(conn, "search", "one", {"x": 1}, max_attempts=2)
    assert task["status"] == "queued"
    claimed = ledger.claim_next(conn, "worker", lease_seconds=60)
    assert claimed is not None
    assert claimed["attempts"] == 1
    assert ledger.mark_running(conn, claimed["id"], claimed["lease_token"], lease_seconds=60)
    assert ledger.heartbeat(conn, claimed["id"], claimed["lease_token"], lease_seconds=60)
    assert ledger.finish(
        conn, claimed["id"], claimed["lease_token"], "succeeded", result={"ok": True}
    )
    finished = ledger.get_task(conn, claimed["id"])
    assert finished["status"] == "succeeded"
    assert finished["result"] == {"ok": True}
    assert ledger.daily_usage(conn)["runs"] == 0  # no run row was created
    conn.close()


def test_ledger_expired_lease_requeues_then_fails(tmp_path):
    conn = ledger.connect(tmp_path / "agent.sqlite3")
    ledger.init_schema(conn)
    ledger.enqueue(conn, "search", "retry", {}, max_attempts=2)
    first = ledger.claim_next(conn, "w1", lease_seconds=60)
    conn.execute(
        "UPDATE tasks SET lease_expires_at='2000-01-01T00:00:00Z' WHERE id=?",
        (first["id"],),
    )
    conn.commit()
    assert ledger.recover_expired(conn) == 1
    assert ledger.get_task(conn, first["id"])["status"] == "queued"
    second = ledger.claim_next(conn, "w2", lease_seconds=60)
    assert second["attempts"] == 2
    conn.execute(
        "UPDATE tasks SET lease_expires_at='2000-01-01T00:00:00Z' WHERE id=?",
        (second["id"],),
    )
    conn.commit()
    assert ledger.recover_expired(conn) == 1
    assert ledger.get_task(conn, first["id"])["status"] == "failed"
    conn.close()


def test_ledger_irreversible_lease_blocks(tmp_path):
    conn = ledger.connect(tmp_path / "agent.sqlite3")
    ledger.init_schema(conn)
    ledger.enqueue(conn, "apply_submit", "submit", {"irreversible": True}, max_attempts=3)
    claimed = ledger.claim_next(conn, "w1", lease_seconds=60)
    assert ledger.mark_running(conn, claimed["id"], claimed["lease_token"], lease_seconds=60)
    conn.execute(
        "UPDATE tasks SET lease_expires_at='2000-01-01T00:00:00Z' WHERE id=?",
        (claimed["id"],),
    )
    conn.commit()
    assert ledger.recover_expired(conn) == 1
    row = ledger.get_task(conn, claimed["id"])
    assert row["status"] == "blocked"
    assert "irreversible" in (row["error"] or "")
    conn.close()


def test_reaper_blocks_dead_irreversible_worker(tmp_path):
    from jobscan.agent.supervisor import reap_dead_workers

    config = _config(tmp_path)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    ledger.enqueue(conn, "apply_submit", "dead", {"irreversible": True}, max_attempts=3)
    claimed = ledger.claim_next(conn, "w1", lease_seconds=600)
    ledger.mark_running(conn, claimed["id"], claimed["lease_token"], pid=999999, lease_seconds=600)
    reaped = reap_dead_workers(conn, config)
    assert reaped[0]["state"] == "blocked"
    row = ledger.get_task(conn, claimed["id"])
    assert row["status"] == "blocked"
    conn.close()


def test_opencode_event_parser():
    stdout = "\n".join(
        [
            json.dumps({"type": "step_start", "sessionID": "ses_1", "part": {}}),
            json.dumps(
                {
                    "type": "tool_use",
                    "sessionID": "ses_1",
                    "part": {
                        "tool": "execute",
                        "state": {"status": "completed", "input": {"code": "x"}, "output": "ok"},
                    },
                }
            ),
            json.dumps(
                {
                    "type": "text",
                    "sessionID": "ses_1",
                    "part": {"type": "text", "text": "intermediate"},
                }
            ),
            json.dumps(
                {
                    "type": "text",
                    "sessionID": "ses_1",
                    "part": {"type": "text", "text": '{"proposals": []}'},
                }
            ),
            json.dumps(
                {
                    "type": "step_finish",
                    "sessionID": "ses_1",
                    "part": {"reason": "stop", "cost": 0.25, "tokens": {"input": 10, "output": 4}},
                }
            ),
        ]
    )
    events, parsed = opencode.parse_event_stream(stdout)
    assert parsed["session_id"] == "ses_1"
    assert parsed["final_text"] == '{"proposals": []}'
    assert parsed["cost"] == 0.25
    assert parsed["input_tokens"] == 10
    assert len(events) == 5
    assert any(event["type"] == "tool_use" for event in events)


def test_extract_json_object_prefers_fenced_block():
    text = 'intro\n```json\n{"proposals": [{"url": "https://x"}]}\n```\ntrailing {"small": true}'
    value = extract_json_object(text, preferred_keys=("proposals",))
    assert value == {"proposals": [{"url": "https://x"}]}


def test_opencode_runner_with_fake_binary(tmp_path):
    script = tmp_path / "fake_opencode"
    script.write_text(
        """#!/usr/bin/env python3
import json, sys
print(json.dumps({"type": "step_start", "sessionID": "ses_fake", "part": {}}))
print(json.dumps({"type": "text", "sessionID": "ses_fake", "part": {"type": "text", "text": "hello"}}))
print(json.dumps({"type": "step_finish", "sessionID": "ses_fake", "part": {"reason": "stop", "cost": 0.01, "tokens": {"input": 3, "output": 2}}}))
""",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    config = dataclasses.replace(
        load_config(),
        opencode_bin=str(script),
        dry_run=False,
        timeout_seconds=30,
        max_prompt_chars=10_000,
    )
    result = opencode.run_prompt(
        "prompt", config=config, agent="test", run_dir=tmp_path / "run"
    )
    assert result.ok
    assert result.session_id == "ses_fake"
    assert result.final_text == "hello"
    assert result.cost == 0.01
    assert Path(result.transcript_path).is_file()
    assert Path(result.prompt_path).read_text() == "prompt"


def test_resolve_plan_values_rejects_missing_path():
    profile = Profile(
        config={"identity": {"first_name": "Kavin"}},
        policy={"application_email": "k@example.com"},
    )
    plan = {
        "actions": [
            {"action": "fill", "target": "@label|First name", "value_from": "profile.identity.first_name"},
            {"action": "fill", "target": "@label|Email", "value_from": "policy.application_email"},
        ]
    }
    resolved = resolve_plan_values(plan, profile, profile.policy)
    assert resolved["actions"][0]["value"] == "Kavin"
    assert resolved["actions"][1]["value"] == "k@example.com"
    assert "value_from" not in resolved["actions"][0]
    with pytest.raises(PlanError):
        resolve_plan_values(
            {"actions": [{"action": "fill", "target": "@label|X", "value_from": "profile.nope"}]},
            profile,
            profile.policy,
        )


def test_computed_date_split_resolves_month_names_and_years():
    profile = Profile(
        config={
            "education": {
                "start_month_year": "08/2023",
                "grad_month_year": "05/2027",
            }
        },
        policy={},
    )
    plan = {
        "actions": [
            {"action": "select", "target": "@label|Start date month*", "value_from": "computed.start_month"},
            {"action": "fill", "target": "@label|Start date year*", "value_from": "computed.start_year"},
            {"action": "select", "target": "@label|End date month*", "value_from": "computed.grad_month"},
            {"action": "fill", "target": "@label|End date year*", "value_from": "computed.grad_year"},
        ]
    }
    resolved = resolve_plan_values(plan, profile, profile.policy)
    assert [step["value"] for step in resolved["actions"]] == [
        "August", "2023", "May", "2027",
    ]


def test_computed_date_split_accepts_month_names_and_rejects_garbage():
    named = Profile(config={"education": {"grad_month_year": "May 2027"}}, policy={})
    resolved = resolve_plan_values(
        {"actions": [{"action": "select", "target": "@label|X", "value_from": "computed.grad_month"}]},
        named,
        named.policy,
    )
    assert resolved["actions"][0]["value"] == "May"
    garbage = Profile(config={"education": {"grad_month_year": "soon"}}, policy={})
    with pytest.raises(PlanError):
        resolve_plan_values(
            {"actions": [{"action": "select", "target": "@label|X", "value_from": "computed.grad_month"}]},
            garbage,
            garbage.policy,
        )


def test_pending_placeholder_fails_closed_instead_of_empty():
    """_pending_user_values placeholders (empty strings) must refuse resolution
    rather than fill an empty dropdown - the user sets them, the plan waits."""
    profile = Profile(config={"education": {"discipline": ""}}, policy={})
    with pytest.raises(PlanError):
        resolve_plan_values(
            {
                "actions": [
                    {
                        "action": "select",
                        "target": "@label|Discipline*",
                        "value_from": "profile.education.discipline",
                    }
                ]
            },
            profile,
            profile.policy,
        )


def test_submit_action_is_deterministic(tmp_path):
    from types import SimpleNamespace

    plan = {
        "actions": [
            {"action": "click", "target": "@button|Submit application"},
            {"action": "textdump"},
        ]
    }
    stripped = _without_submit_actions(plan)
    assert [step["action"] for step in stripped["actions"]] == ["textdump"]

    navigation = {
        "actions": [
            {"action": "click", "target": "@button|Apply"},
            {"action": "fill", "target": "@label|First name", "value_from": "profile.identity.first_name"},
            {"action": "click", "target": "@button|Submit"},
        ]
    }
    kept = _without_submit_actions(navigation)
    assert [step.get("target") for step in kept["actions"]] == ["@button|Apply", "@label|First name"]
    portal = SimpleNamespace(submit_labels=("Submit application",))
    appended = _append_submit({"actions": []}, portal)
    assert appended["actions"][0] == {
        "action": "click",
        "target": "@button|Submit application",
    }
    assert appended["actions"][1] == {"action": "textdump"}
    from jobscan.apply import runner as apply_runner

    apply_runner.validate_plan(appended, tmp_path, submit=True)


def test_search_handler_rejects_agency_without_network(tmp_path):
    config = _config(tmp_path)
    _scan_db(config.scan_db)
    ctx, conn = _ctx(
        config,
        tmp_path,
        "search",
        {"leads": [{"lead_key": "l1", "company": "Randstad", "title": "Engineer"}]},
    )
    try:
        handler = SearchHandler()
        prepared = handler.prepare(ctx)
        assert prepared.prompt
        run = OpenCodeRun(
            ok=True,
            final_text=json.dumps(
                {
                    "proposals": [
                        {
                            "company": "Randstad",
                            "url": "https://www.randstad.com.sg/jobs/1",
                            "evidence": "test",
                        }
                    ]
                }
            ),
        )
        result = handler.apply(ctx, run)
        assert result["accepted"] == []
        assert result["rejected"][0]["reason"]
    finally:
        conn.close()


def test_search_discovery_prepare_with_no_leads(tmp_path):
    config = _config(tmp_path)
    _scan_db(config.scan_db)
    ctx, conn = _ctx(
        config, tmp_path, "search", {"mode": "discover", "leads": []}
    )
    try:
        handler = SearchHandler()
        prepared = handler.prepare(ctx)
        # The whole point of discovery: an empty lead queue still runs.
        assert prepared.skip_result is None
        assert prepared.prompt
        assert '"mode": "discover"' in prepared.prompt
        for title in config.search.titles:
            assert title in prepared.prompt
        assert '"max_searches"' in prepared.prompt
        assert '"known_employers"' in prepared.prompt
    finally:
        conn.close()


def test_search_resolve_mode_still_skips_without_leads(tmp_path):
    config = _config(tmp_path)
    _scan_db(config.scan_db)
    ctx, conn = _ctx(config, tmp_path, "search", {"leads": []})
    try:
        handler = SearchHandler()
        prepared = handler.prepare(ctx)
        assert prepared.skip_result == {"accepted": 0, "reason": "no unresolved leads"}
        assert prepared.prompt == ""
    finally:
        conn.close()


def test_enqueue_search_discover_runs_without_leads(tmp_path, capsys):
    config_path = tmp_path / "agent.json"
    config_path.write_text(
        json.dumps(
            {
                "db_path": str(tmp_path / "agent.sqlite3"),
                "scan_db": str(tmp_path / "jobscan.sqlite3"),
                "apply_db": str(tmp_path / "applications.sqlite3"),
                "search": {
                    "enabled": True,
                    "titles": ["software engineer"],
                    "max_proposals": 3,
                    "max_searches": 4,
                },
            }
        ),
        encoding="utf-8",
    )
    assert (
        agent_cli.main(
            ["--config", str(config_path), "enqueue-search", "--discover"]
        )
        == 0
    )
    first = json.loads(capsys.readouterr().out)
    assert first["enqueued"] == 1
    assert first["mode"] == "discover"
    assert first["leads"] == 0

    conn = ledger.connect(tmp_path / "agent.sqlite3")
    ledger.init_schema(conn)
    try:
        tasks = ledger.list_tasks(conn, kind="search")
        assert len(tasks) == 1
        assert tasks[0]["payload"]["mode"] == "discover"
        assert tasks[0]["payload"]["leads"] == []
        assert tasks[0]["payload"]["max_searches"] == 4
    finally:
        conn.close()

    # Same day: the dedupe key prevents a second discovery task.
    assert (
        agent_cli.main(
            ["--config", str(config_path), "enqueue-search", "--discover"]
        )
        == 0
    )
    second = json.loads(capsys.readouterr().out)
    assert second["task_id"] == first["task_id"]
    conn = ledger.connect(tmp_path / "agent.sqlite3")
    ledger.init_schema(conn)
    try:
        assert len(ledger.list_tasks(conn, kind="search")) == 1
    finally:
        conn.close()

    # Without --discover the empty queue still refuses to enqueue leads work.
    assert (
        agent_cli.main(["--config", str(config_path), "enqueue-search"]) == 0
    )
    third = json.loads(capsys.readouterr().out)
    assert third["enqueued"] == 0
    assert third["reason"] == "no unresolved leads"


def test_search_handler_rejects_tracked_and_duplicate_boards(tmp_path, monkeypatch):
    from jobscan import db as scan_db

    config = _config(
        tmp_path,
        search=dataclasses.replace(load_config().search, max_leads=3, max_proposals=6),
    )
    _scan_db(config.scan_db)
    seed = scan_db.connect(config.scan_db)
    scan_db.upsert_board(
        seed,
        source="greenhouse",
        board="acme",
        company="Acme",
        now="2026-01-01T00:00:00Z",
    )
    seed.close()
    # No network: the handler must reject before its validation fetch.
    monkeypatch.setattr(
        "jobscan.agent.handlers.search.validate_candidate",
        lambda candidate, client, require_sg=True: (True, 3, ""),
    )
    ctx, conn = _ctx(
        config,
        tmp_path,
        "search",
        {"mode": "discover", "leads": []},
    )
    try:
        handler = SearchHandler()
        run = OpenCodeRun(
            ok=True,
            final_text=json.dumps(
                {
                    "proposals": [
                        {"company": "Acme", "url": "https://boards.greenhouse.io/acme"},
                        {"company": "Beta", "url": "https://boards.greenhouse.io/beta"},
                        {"company": "Beta", "url": "https://boards.greenhouse.io/beta"},
                        {"company": "LinkedIn", "url": "https://www.linkedin.com/jobs/1"},
                    ],
                    "notes": "test batch",
                }
            ),
        )
        result = handler.apply(ctx, run)
        assert [item["company"] for item in result["accepted"]] == ["Beta"]
        reasons = {item["index"]: item["reason"] for item in result["rejected"]}
        assert "board already tracked" in reasons[0]
        assert "duplicate proposal" in reasons[2]
        assert "not a direct employer/ATS URL" in reasons[3]
    finally:
        conn.close()


def test_search_worker_fails_when_opencode_run_fails(tmp_path):
    from jobscan.agent.worker import run_task

    script = tmp_path / "fake_opencode"
    script.write_text(
        """#!/usr/bin/env python3
import sys
sys.stderr.write("opencode: browse disconnected before any search ran\n")
sys.exit(3)
""",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    config = _config(
        tmp_path,
        opencode_bin=str(script),
        max_attempts=1,
        retry_backoff_seconds=10,
    )
    _scan_db(config.scan_db)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    ledger.enqueue(
        conn,
        "search",
        "fail:1",
        {"mode": "discover", "leads": []},
        max_attempts=1,
    )
    claimed = ledger.claim_next(conn, "test", lease_seconds=120)
    try:
        result = run_task(
            int(claimed["id"]), str(claimed["lease_token"]), config, worker_id="test"
        )
        # A failed run must never look like success.
        assert result["status"] == "failed"
        row = ledger.get_task(conn, int(claimed["id"]))
        assert row["status"] == "failed"
        assert row["result"] is None
        assert "browse disconnected" in (row["error"] or "")
        runs = ledger.task_runs(conn, int(claimed["id"]))
        assert runs and runs[0]["error"]
    finally:
        conn.close()


def test_apply_handler_prepares_review_plan(tmp_path):
    config = _config(tmp_path)
    _scan_db(config.scan_db)
    applied = apply_queue.enqueue_jobs(
        [
            {
                "company": "Acme",
                "title": "Graduate Software Engineer",
                "location": "Singapore",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
                "source": "greenhouse",
                "ats": "greenhouse",
                "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
                "job_id": "acme-1",
            }
        ],
        db_path=config.apply_db,
        validate_url=lambda url: None,
    )
    assert applied["inserted"] == 1
    job = apply_queue.list_jobs(db_path=config.apply_db)[0]
    ctx, conn = _ctx(
        config,
        tmp_path,
        "apply",
        {"application_id": job["id"], "mode": "review"},
    )
    try:
        handler = ApplyHandler()
        prepared = handler.prepare(ctx)
        assert prepared.prompt
        run = OpenCodeRun(
            ok=True,
            final_text=json.dumps(
                {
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
            ),
        )
        result = handler.apply(ctx, run)
        assert result["status"] == "needs_review"
        stored = apply_queue.get_job(job["id"], db_path=config.apply_db)
        assert stored["status"] == "needs_review"
    finally:
        conn.close()


def test_apply_handler_auto_appends_one_submit(tmp_path, monkeypatch):
    config = _config(
        tmp_path,
        apply=dataclasses.replace(
            load_config().apply,
            enabled=True,
            mode="auto",
            submit=True,
            predump=False,
        ),
    )
    _scan_db(config.scan_db)
    apply_queue.enqueue_jobs(
        [
            {
                "company": "Acme",
                "title": "Graduate Software Engineer",
                "location": "Singapore",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
                "source": "greenhouse",
                "ats": "greenhouse",
                "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
                "job_id": "acme-1",
            }
        ],
        db_path=config.apply_db,
        validate_url=lambda url: None,
    )
    job = apply_queue.list_jobs(db_path=config.apply_db)[0]
    ctx, conn = _ctx(config, tmp_path, "apply", {"application_id": job["id"], "mode": "auto"})
    submitted = {}
    try:
        handler = ApplyHandler()
        handler.prepare(ctx)
        monkeypatch.setattr(apply_runner, "_deterministic_preflight", lambda job_file, plan: {})
        monkeypatch.setattr(
            apply_runner,
            "run_fill",
            lambda *args, **kwargs: (
                '{"event":"text_after_submit","text":"Thank you for your application",'
                '"url":"https://boards.greenhouse.io/acme/jobs/1"}\n'
                '{"status":"done","submitted":true,'
                '"final_url":"https://boards.greenhouse.io/acme/jobs/1","log":[]}'
            ),
        )
        monkeypatch.setattr(
            apply_runner,
            "build_confirmation_evidence",
            lambda job_file, output_file: {
                "kind": "confirmation_page",
                "job_id": "acme-1",
                "final_url": "https://boards.greenhouse.io/acme/jobs/1",
                "confirmation_text": "Thank you for your application",
                "artifact_path": str(tmp_path / "shot.png"),
                "artifact_sha256": "0" * 64,
            },
        )

        def _mark(job_id, token, evidence, **kwargs):
            submitted.update({"job_id": job_id, "evidence": evidence})

        monkeypatch.setattr(apply_queue, "mark_submitted", _mark)
        run = OpenCodeRun(
            ok=True,
            final_text=json.dumps(
                {
                    "plan": {
                        "actions": [
                            {
                                "action": "fill",
                                "target": "@label|First name",
                                "value_from": "profile.identity.first_name",
                            }
                        ]
                    },
                    "needs_human": "",
                }
            ),
        )
        result = handler.apply(ctx, run)
        assert result["status"] == "submitted"
        assert submitted["job_id"] == job["id"]
        plan = json.loads((ctx.run_dir / "plan.final.json").read_text())
        assert [step["action"] for step in plan["actions"]][-2:] == ["click", "textdump"]
    finally:
        conn.close()


def test_supervisor_tick_skips_when_no_leads(tmp_path):
    from jobscan.agent.supervisor import tick

    config = _config(tmp_path)
    _scan_db(config.scan_db)
    conn = ledger.connect(config.db_path)
    ledger.init_schema(conn)
    ledger.enqueue(conn, "search", "empty", {"leads": []})
    conn.close()
    result = tick(config, spawn=False, max_tasks=1)
    assert result["status"] == "ok"
    assert result["started"][0]["result"]["status"] == "succeeded"
    status = __import__("jobscan.agent.supervisor", fromlist=["status"]).status(config)
    assert status["tasks"].get("succeeded") == 1


def test_config_rejects_submit_in_review_mode(tmp_path):
    path = tmp_path / "agent.json"
    path.write_text(
        json.dumps({"apply": {"enabled": True, "mode": "review", "submit": True}}),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_config(path)


def test_application_tools_are_task_scoped(tmp_path, monkeypatch):
    from jobscan.agent import tools

    config = _config(tmp_path)
    monkeypatch.setenv("JOBSCAN_TASK_APPLICATION_ID", "5")
    with pytest.raises(ValueError):
        tools.application_get(6, config)
    with pytest.raises(ValueError):
        tools.form_dump(7, config)
    with pytest.raises(ValueError):
        tools.plan_validate(8, {"actions": []}, config)
    with pytest.raises(ValueError):
        tools.application_mark(9, "blocked", "test", config)


def test_mcp_server_lists_tools(tmp_path):
    env = os.environ.copy()
    env["JOBSCAN_AGENT_DB"] = str(tmp_path / "agent.sqlite3")
    process = subprocess.Popen(
        [sys.executable, "-m", "jobscan.agent.mcp"],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    assert process.stdin and process.stdout
    try:
        process.stdin.write(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                }
            )
            + "\n"
        )
        process.stdin.flush()
        first = json.loads(process.stdout.readline())
        assert first["result"]["serverInfo"]["name"] == "jobscan"
        process.stdin.write(
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}) + "\n"
        )
        process.stdin.flush()
        second = json.loads(process.stdout.readline())
        names = [tool["name"] for tool in second["result"]["tools"]]
        assert "jobscan_search_probe" in names
        assert "jobscan_form_dump" in names
        assert "jobscan_application_mark" in names
        assert not any("submit" in name for name in names)
    finally:
        process.terminate()
        process.wait(timeout=5)
