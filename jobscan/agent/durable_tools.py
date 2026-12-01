"""One jobscan tool call per process, for the pi-durable worker.

The durable worker spawns this module for each model-issued tool call.  The
process is task-scoped: ``JOBSCAN_TASK_APPLICATION_ID`` (set per worker turn)
makes cross-application tool calls fail in code, not only in prompts — the scope
gap the opencode MCP path could not close because opencode shared one MCP
server process across sessions.

Output contract: one JSON object on stdout, exit 0 (errors are ordinary tool
results so the model can react); exit 2 only for an unrecognised invocation.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from typing import Any

from . import tools
from .config import AgentConfig, load_config


def _pending(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.search_pending(int(args.get("limit") or 12), config=config)


def _probe(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.search_probe(
        company=str(args.get("company") or ""),
        url=str(args.get("url") or ""),
        config=config,
    )


def _resolve(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.search_resolve(
        lead_key=str(args.get("lead_key") or ""),
        register=bool(args.get("register")),
        config=config,
    )


def _register(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.search_register(
        url=str(args.get("url") or ""),
        company=str(args.get("company") or ""),
        config=config,
    )


def _postings(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.search_postings(
        query=str(args.get("query") or ""),
        limit=int(args.get("limit") or 20),
        config=config,
    )


def _application_get(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.application_get(int(args.get("application_id") or 0), config=config)


def _form_dump(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.form_dump(int(args.get("application_id") or 0), config=config)


def _plan_validate(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    # The harness may serialise the plan argument to a JSON string; the shared
    # validator accepts both, so pass it through unchanged.
    plan = args.get("plan")
    if not isinstance(plan, (dict, str)):
        return {"ok": False, "error": "plan must be a JSON object or a JSON string"}
    return tools.plan_validate(int(args.get("application_id") or 0), plan, config=config)


def _profile_catalog(_args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.profile_catalog_tool(config=config)


def _application_mark(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.application_mark(
        int(args.get("application_id") or 0),
        status=str(args.get("status") or ""),
        reason=str(args.get("reason") or ""),
        config=config,
    )


def _policy_summary(_args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    return tools.policy_summary(config=config)


def _resume_build(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    focus = args.get("focus_keywords")
    if isinstance(focus, str):
        focus = [item.strip() for item in focus.split(",") if item.strip()]
    elif not isinstance(focus, list):
        focus = None
    return tools.resume_build(
        int(args.get("application_id") or 0),
        jd_text=str(args.get("jd_text") or ""),
        focus_keywords=focus,
        config=config,
    )


def _infer_answers(args: dict[str, Any], config: AgentConfig) -> dict[str, Any]:
    questions = args.get("questions")
    if isinstance(questions, str):
        try:
            questions = json.loads(questions)
        except ValueError:
            return {"ok": False, "error": "questions must be a JSON list or object"}
    if isinstance(questions, dict):
        questions = [questions]
    if not isinstance(questions, list):
        return {"ok": False, "error": "questions must be a list of form field objects"}
    return tools.infer_answers_tool(
        int(args.get("application_id") or 0),
        questions,
        jd_text=str(args.get("jd_text") or ""),
        config=config,
    )


TOOL_ACTIONS: dict[str, Callable[[dict[str, Any], AgentConfig], dict[str, Any]]] = {
    "jobscan_search_pending": _pending,
    "jobscan_search_probe": _probe,
    "jobscan_search_resolve": _resolve,
    "jobscan_search_register": _register,
    "jobscan_postings": _postings,
    "jobscan_application_get": _application_get,
    "jobscan_form_dump": _form_dump,
    "jobscan_plan_validate": _plan_validate,
    "jobscan_profile_catalog": _profile_catalog,
    "jobscan_application_mark": _application_mark,
    "jobscan_policy_summary": _policy_summary,
    "jobscan_resume_build": _resume_build,
    "jobscan_infer_answers": _infer_answers,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", help="tool name, e.g. jobscan_policy_summary")
    parser.add_argument("arguments", help="JSON object of tool arguments")
    args = parser.parse_args(argv)

    action = TOOL_ACTIONS.get(str(args.tool).strip())
    if action is None:
        print(
            json.dumps({"ok": False, "error": f"unknown tool: {args.tool}"}, sort_keys=True)
        )
        return 2
    try:
        payload = json.loads(args.arguments or "{}")
        if not isinstance(payload, dict):
            raise ValueError("tool arguments must be a JSON object")
    except ValueError as error:
        print(json.dumps({"ok": False, "error": f"invalid arguments: {error}"}, sort_keys=True))
        return 2

    # load_config honours JOBSCAN_AGENT_CONFIG; the durable worker passes the
    # task's environment through, so every call resolves the same policy file.
    config = load_config(None)
    try:
        result = action(payload, config)
    except Exception as error:  # noqa: BLE001 - a tool error is a model-facing result
        result = {"ok": False, "error": f"{type(error).__name__}: {error}"[:800]}
    print(json.dumps(result, default=str, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
