"""Minimal MCP stdio server for the jobscan tool surface.

Only typed tools are exposed.  The agent never gets a shell from this server;
``browse`` is a separate MCP server for browser work.  Keeping this process
small also means it can be started by opencode with no extra dependencies.
"""

from __future__ import annotations

import json
import sys
import traceback
from typing import Any

from . import tools

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "jobscan"
SERVER_VERSION = "1.0.0"


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "jobscan_search_pending",
        "description": "List unresolved Singapore job leads from the scanner database.",
        "inputSchema": _schema(
            {"limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 12}}
        ),
    },
    {
        "name": "jobscan_search_probe",
        "description": (
            "Resolve a company name or careers URL to an employer-owned ATS board and "
            "validate that it has Singapore roles. Read-only; does not register."
        ),
        "inputSchema": _schema(
            {
                "company": {"type": "string", "maxLength": 200},
                "url": {"type": "string", "maxLength": 1000},
            }
        ),
    },
    {
        "name": "jobscan_search_resolve",
        "description": "Resolve one lead_key end to end, optionally registering the validated board.",
        "inputSchema": _schema(
            {
                "lead_key": {"type": "string", "minLength": 1, "maxLength": 300},
                "register": {"type": "boolean", "default": False},
            },
            ["lead_key"],
        ),
    },
    {
        "name": "jobscan_search_register",
        "description": (
            "Validate a URL again and register it as an auto-discovered board. "
            "The tool re-fetches the board; it never trusts a model-supplied job count."
        ),
        "inputSchema": _schema(
            {
                "url": {"type": "string", "minLength": 8, "maxLength": 1000},
                "company": {"type": "string", "maxLength": 200},
            },
            ["url"],
        ),
    },
    {
        "name": "jobscan_postings",
        "description": "Search open postings already tracked by the scanner.",
        "inputSchema": _schema(
            {
                "query": {"type": "string", "maxLength": 200},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            }
        ),
    },
    {
        "name": "jobscan_application_get",
        "description": "Read one queued application without changing its state.",
        "inputSchema": _schema(
            {"application_id": {"type": "integer", "minimum": 1}}, ["application_id"]
        ),
    },
    {
        "name": "jobscan_form_dump",
        "description": (
            "Run the deterministic Playwright form inspector for one application. "
            "Returns labels, types, required flags and options; does not submit."
        ),
        "inputSchema": _schema(
            {"application_id": {"type": "integer", "minimum": 1}}, ["application_id"]
        ),
    },
    {
        "name": "jobscan_plan_validate",
        "description": (
            "Resolve value_from references and validate a proposed plan without submitting. "
            "Returns the validation error when the plan is unsafe."
        ),
        "inputSchema": _schema(
            {
                "application_id": {"type": "integer", "minimum": 1},
                "plan": {"type": "object"},
            },
            ["application_id", "plan"],
        ),
    },
    {
        "name": "jobscan_profile_catalog",
        "description": (
            "List allowed value_from paths and their types. Never returns personal values."
        ),
        "inputSchema": _schema({}),
    },
    {
        "name": "jobscan_application_mark",
        "description": (
            "Mark an application needs_review or blocked with a reason. "
            "There is deliberately no submit tool."
        ),
        "inputSchema": _schema(
            {
                "application_id": {"type": "integer", "minimum": 1},
                "status": {"type": "string", "enum": ["needs_review", "blocked"]},
                "reason": {"type": "string", "minLength": 1, "maxLength": 500},
            },
            ["application_id", "status", "reason"],
        ),
    },
    {
        "name": "jobscan_policy_summary",
        "description": "Redacted policy summary: sponsorship, salary, upload allowlist.",
        "inputSchema": _schema({}),
    },
    {
        "name": "jobscan_resume_build",
        "description": (
            "Build a verified 1-page ATS keyword-tailored PDF resume for this application "
            "grounded strictly in the candidate's verified resume bank. Returns ATS metrics "
            "and value_from 'computed.tailored_resume_pdf'."
        ),
        "inputSchema": _schema(
            {
                "application_id": {"type": "integer", "minimum": 1},
                "jd_text": {"type": "string", "maxLength": 20000},
                "focus_keywords": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 60},
                    "maxItems": 25,
                },
            },
            ["application_id"],
        ),
    },
    {
        "name": "jobscan_infer_answers",
        "description": (
            "Infer answers for vague, compound, dropdown, or open-ended form questions from "
            "the candidate config and JD. Persists local bindings and returns redacted "
            "value_from ('inferred.<key>') references without exposing raw PII."
        ),
        "inputSchema": _schema(
            {
                "application_id": {"type": "integer", "minimum": 1},
                "questions": {"type": "array", "items": {"type": "object"}},
                "jd_text": {"type": "string", "maxLength": 20000},
            },
            ["application_id", "questions"],
        ),
    },
]


def _dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "jobscan_search_pending":
        return tools.search_pending(int(args.get("limit") or 12))
    if name == "jobscan_search_probe":
        return tools.search_probe(str(args.get("company") or ""), str(args.get("url") or ""))
    if name == "jobscan_search_resolve":
        return tools.search_resolve(
            str(args.get("lead_key") or ""), bool(args.get("register"))
        )
    if name == "jobscan_search_register":
        return tools.search_register(
            str(args.get("url") or ""), str(args.get("company") or "")
        )
    if name == "jobscan_postings":
        return tools.search_postings(str(args.get("query") or ""), int(args.get("limit") or 20))
    if name == "jobscan_application_get":
        return tools.application_get(int(args.get("application_id") or 0))
    if name == "jobscan_form_dump":
        return tools.form_dump(int(args.get("application_id") or 0))
    if name == "jobscan_plan_validate":
        plan = args.get("plan")
        return tools.plan_validate(
            int(args.get("application_id") or 0), plan if isinstance(plan, dict) else {}
        )
    if name == "jobscan_profile_catalog":
        return tools.profile_catalog_tool()
    if name == "jobscan_application_mark":
        return tools.application_mark(
            int(args.get("application_id") or 0),
            str(args.get("status") or ""),
            str(args.get("reason") or ""),
        )
    if name == "jobscan_policy_summary":
        return tools.policy_summary()
    if name == "jobscan_resume_build":
        focus = args.get("focus_keywords")
        return tools.resume_build(
            int(args.get("application_id") or 0),
            jd_text=str(args.get("jd_text") or ""),
            focus_keywords=focus if isinstance(focus, list) else None,
        )
    if name == "jobscan_infer_answers":
        questions = args.get("questions")
        return tools.infer_answers_tool(
            int(args.get("application_id") or 0),
            questions if isinstance(questions, list) else [],
            jd_text=str(args.get("jd_text") or ""),
        )
    raise KeyError(f"unknown tool: {name}")


def _send(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, separators=(",", ":"), default=str) + "\n")
    sys.stdout.flush()


def _error(request_id: Any, code: int, message: str) -> None:
    _send({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    method = str(request.get("method") or "")
    request_id = request.get("id")
    params = request.get("params") if isinstance(request.get("params"), dict) else {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "Deterministic jobscan tools. Search tools validate before writing; "
                    "apply tools can inspect and mark for review but never submit."
                ),
            },
        }
    if method in {"notifications/initialized", "notifications/cancelled"}:
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOL_DEFINITIONS}}
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments")
        if not isinstance(arguments, dict):
            arguments = {}
        try:
            result = _dispatch(name, arguments)
        except Exception as error:  # noqa: BLE001 - MCP must return a tool error
            print(f"jobscan mcp tool error: {name}: {error}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [
                        {"type": "text", "text": json.dumps({"ok": False, "error": str(error)})}
                    ],
                    "isError": True,
                },
            }
        is_error = isinstance(result, dict) and result.get("ok") is False
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(result, indent=2, sort_keys=True, default=str),
                    }
                ],
                "isError": bool(is_error),
            },
        }
    _error(request_id, -32601, f"method not found: {method}")
    return None


def main() -> int:
    print(f"{SERVER_NAME} mcp {SERVER_VERSION} ready", file=sys.stderr)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            _error(None, -32700, "parse error")
            continue
        if not isinstance(request, dict):
            _error(None, -32600, "invalid request")
            continue
        response = handle(request)
        if response is not None:
            _send(response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
