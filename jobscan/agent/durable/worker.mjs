#!/usr/bin/env node
/**
 * One durable pi-durable model turn for a jobscan agent task.
 *
 * Invoked by jobscan/agent/durable_adapter.py as:
 *   node worker.mjs --manifest <run_dir>/manifest.json
 *
 * Contract (single JSON object on the last stdout line):
 *   { ok, session_id, final_text, cost, input_tokens, output_tokens, reports }
 *
 * Durability rules this worker implements (verified against
 * @earendil-works/pi-durable@1.6.1 docs):
 *   - One conversation per ledger task, reused across worker processes via the
 *     conversation id (the ledger stores it as tasks.session_id).
 *   - The prompt is admitted with a stable requestId (task id + operator turn),
 *     so a worker killed mid-turn resumes the SAME submission on the next
 *     attempt instead of submitting a second one.
 *   - Every tool call is its own durable task with its intent committed before
 *     execute().  No tool declares replay:"safe": browser and dump actions have
 *     external effects, so a call cut off by a crash comes back to the model as
 *     an `interrupted` error result that it must re-inspect and re-decide —
 *     never an automatic replay of a page action.
 *   - The browse session for apply tasks is created HERE with a pinned origin
 *     allowlist from the queue row, and the model is only offered execute on
 *     that fixed session: origin scoping is relay-enforced, not prompt-requested.
 */

import { appendFileSync, readFileSync, writeFileSync } from "node:fs";
import { execFile } from "node:child_process";
import { dirname, resolve } from "node:path";

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import {
	Harness,
	ToolTask,
	UsageDoc,
	createRegistry,
	defineExtension,
	defineTool,
	hook,
} from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { arr, bool, num, obj, opt, str, unknown } from "@earendil-works/pi-schema";
import { createModels } from "@earendil-works/pi-ai/models";
import { anthropicProvider } from "@earendil-works/pi-ai/providers/anthropic";
import { openaiProvider } from "@earendil-works/pi-ai/providers/openai";
import { opencodeGoProvider } from "@earendil-works/pi-ai/providers/opencode-go";
import { fauxProvider } from "@earendil-works/pi-ai/providers/faux";

const context = BACKGROUND_CONTEXT;

function parseArgs(argv) {
	const out = {};
	for (let i = 0; i < argv.length; i++) {
		if (argv[i] === "--manifest") out.manifest = argv[++i];
	}
	if (!out.manifest) {
		process.stderr.write("usage: node worker.mjs --manifest <manifest.json>\n");
		process.exit(2);
	}
	return out;
}

function fail(message, extra = {}) {
	const payload = { ok: false, error: String(message).slice(0, 2000), ...extra };
	process.stdout.write(JSON.stringify(payload) + "\n");
	process.exitCode = 1;
}

/** One subprocess call with a timeout; never throws. */
function runCommand(binary, args, { timeoutMs, env, cwd, maxBuffer }) {
	return new Promise((resolvePromise) => {
		execFile(
			binary,
			args,
			{ timeout: timeoutMs, maxBuffer, env, cwd },
			(error, stdout, stderr) => resolvePromise({ error, stdout: String(stdout ?? ""), stderr: String(stderr ?? "") }),
		);
	});
}

/* ------------------------------------------------------------------ */
/* jobscan tool bridge: one Python process per call, task-scoped env.  */
/* ------------------------------------------------------------------ */

function textResult({ error, stdout, stderr }) {
	const text = (stdout || "").trim() || (stderr || "").trim() || (error ? String(error.message || error) : "");
	let isError = Boolean(error);
	let parsed = null;
	try {
		parsed = JSON.parse(text);
		if (parsed && typeof parsed === "object" && parsed.ok === false) isError = true;
	} catch {
		isError = true;
	}
	return { text: String(text).slice(0, 60_000), isError };
}

function jobscanExtension(manifest) {
	const env = { ...process.env, ...(manifest.tool_env || {}) };
	const run = (name, args) =>
		runCommand(manifest.python_bin, ["-m", manifest.durable_tools_module, name, JSON.stringify(args)], {
			timeoutMs: (manifest.tool_timeout_seconds || 150) * 1000,
			env,
			cwd: manifest.root,
			maxBuffer: 32 * 1024 * 1024,
		}).then((raw) => {
			const { text, isError } = textResult(raw);
			return { output: [{ type: "text", text }], isError };
		});

	const s = str();
	const tool = (name, description, parameters) => defineTool({ name, description, parameters, execute: (args) => run(name, args) });

	return defineExtension({
		name: "jobscan",
		tools: [
			tool("jobscan_search_pending", "List unresolved Singapore job leads from the scanner database.", obj({ limit: opt(num()) })),
			tool(
				"jobscan_search_probe",
				"Resolve a company name or careers URL to an employer-owned ATS board and validate it has Singapore roles. Read-only.",
				obj({ company: opt(s), url: opt(s) }),
			),
			tool("jobscan_search_resolve", "Resolve one lead_key end to end, optionally registering the validated board.", obj({ lead_key: s, register: opt(bool()) })),
			tool("jobscan_search_register", "Register an employer board after a fresh validation fetch.", obj({ url: s, company: opt(s) })),
			tool("jobscan_postings", "Search tracked postings.", obj({ query: opt(s), limit: opt(num()) })),
			tool("jobscan_application_get", "Read one application queue row (status, URL, ATS, portal).", obj({ application_id: num() })),
			tool("jobscan_form_dump", "Run the deterministic form inspector and return labels, types, required flags, options.", obj({ application_id: num() })),
			tool("jobscan_plan_validate", "Resolve value_from references locally and validate a candidate plan without submitting.", obj({ application_id: num(), plan: unknown() })),
			tool("jobscan_profile_catalog", "List value_from paths (never values).", obj({})),
			tool(
				"jobscan_application_mark",
				"Mark an application needs_review or blocked with a reason. Cannot submit.",
				obj({ application_id: num(), status: str(), reason: str() }),
			),
			tool("jobscan_policy_summary", "Redacted sponsorship/salary/upload policy summary.", obj({})),
			tool(
				"jobscan_resume_build",
				"Build a verified 1-page ATS keyword-tailored PDF resume for this application grounded strictly in the candidate's verified resume bank. Returns ATS coverage metrics and value_from 'computed.tailored_resume_pdf'.",
				obj({
					application_id: num(),
					jd_text: opt(s),
					focus_keywords: opt(arr(s)),
				}),
			),
			tool(
				"jobscan_infer_answers",
				"Infer answers for vague, compound, dropdown, or open-ended form questions from the candidate config and JD. Persists local bindings and returns redacted value_from ('inferred.<key>') references and reasoning without exposing raw PII.",
				obj({
					application_id: num(),
					questions: unknown(),
					jd_text: opt(s),
				}),
			),
		],
	});
}

/* ------------------------------------------------------------------ */
/* browse bridge: fixed session, relay-enforced origin allowlist.       */
/* ------------------------------------------------------------------ */

function browseExtension(manifest) {
	if (!manifest.browse || !manifest.browse.enabled) return null;
	const cli = manifest.browse.cli;
	const session = manifest.browse.session;
	const timeoutMs = (manifest.browse.execute_timeout_seconds || 120) * 1000;
	const runCli = (args) =>
		runCommand(manifest.node_bin, [cli, ...args], { timeoutMs, env: process.env, cwd: manifest.root, maxBuffer: 16 * 1024 * 1024 });

	const execute = defineTool({
		name: "browse_execute",
		description:
			"Run Playwright code against the task's browse session (the user's real, authenticated browser). " +
			"The session's origin allowlist is enforced by the relay. Use the inspect-act-verify loop; " +
			"hand CAPTCHAs and 2FA back with handoff(); never solve them. The session is fixed for this task.",
		parameters: obj({ code: str() }),
		execute: async (args) => {
			const raw = await runCli(["execute", "--session", session, "--json", String(args.code)]);
			const text = (raw.stdout || "").trim() || (raw.stderr || "").trim() || String(raw.error || "browse execute produced no output");
			let isError = Boolean(raw.error);
			try {
				const envelope = JSON.parse(text);
				if (envelope && typeof envelope === "object") {
					if (envelope.isError === true || envelope.ok === false) isError = true;
					const aftermath = envelope.aftermath ? ` [aftermath: ${JSON.stringify(envelope.aftermath).slice(0, 400)}]` : "";
					return {
						output: [{ type: "text", text: String(envelope.text ?? text).slice(0, 60_000) + aftermath }],
						isError,
					};
				}
			} catch {
				isError = true;
			}
			return { output: [{ type: "text", text: text.slice(0, 60_000) }], isError };
		},
	});

	const tools = [execute];
	if (!manifest.browse.pinned) {
		// Search tasks choose their own origins; the relay still enforces whatever
		// session allowlist is set here, and only this task's fixed session is used.
		tools.push(
			defineTool({
				name: "browse_session_origins",
				description:
					"Set this task's browse session origin allowlist (https origins or host patterns, at most 8). " +
					"Set it before browsing: the relay refuses navigation outside the list.",
				parameters: obj({ allowed_origins: arr(str()) }),
				execute: async (args) => {
					const origins = (Array.isArray(args.allowed_origins) ? args.allowed_origins : [])
						.map((item) => String(item || "").trim())
						.filter(Boolean)
						.slice(0, 8);
					if (!origins.length) return { output: [{ type: "text", text: "no origins given" }], isError: true };
					const raw = await runCli(["session", "allow", ...origins, "--session", session, "--json"]);
					const { text, isError } = textResult(raw);
					return { output: [{ type: "text", text: text || "allowlist set" }], isError };
				},
			}),
		);
	}
	return defineExtension({ name: "browse", tools });
}

/* ------------------------------------------------------------------ */
/* Audit hook: append-only tool-call transcript, like opencode's.      */
/* ------------------------------------------------------------------ */

function auditExtension(manifest) {
	const transcriptPath = resolve(manifest.run_dir, "transcript.jsonl");
	const clip = (value, limit) => {
		try {
			const text = typeof value === "string" ? value : JSON.stringify(value);
			return text.length > limit ? text.slice(0, limit) + "…[truncated]" : text;
		} catch {
			return String(value);
		}
	};
	return defineExtension({
		name: "audit",
		hooks: [
			hook(ToolTask, {
				afterTool: (call, result) => {
					try {
						appendFileSync(
							transcriptPath,
							JSON.stringify({
								at: new Date().toISOString(),
								tool: String(call?.name ?? "unknown"),
								arguments: clip(call?.arguments ?? {}, 1200),
								isError: Boolean(result?.isError),
								output: clip(
									(result?.output ?? []).map((block) => (block && block.type === "text" ? block.text : `[${block?.type}]`)).join("\n"),
									1600,
								),
							}) + "\n",
						);
					} catch {
						/* the transcript is best-effort; never break a tool result */
					}
					return undefined;
				},
			}),
		],
	});
}

/* ------------------------------------------------------------------ */
/* Provider + model wiring.                                            */
/* ------------------------------------------------------------------ */

const PROVIDERS = {
	"opencode-go": () => opencodeGoProvider(),
	anthropic: () => anthropicProvider(),
	openai: () => openaiProvider(),
	faux: () => fauxProvider().provider,
};

function buildModels(manifest) {
	const factory = PROVIDERS[manifest.model.provider];
	if (!factory) throw new Error(`unsupported durable provider: ${manifest.model.provider}`);
	const models = createModels();
	models.setProvider(factory());
	return models;
}

/* ------------------------------------------------------------------ */
/* Main turn.                                                          */
/* ------------------------------------------------------------------ */

async function main() {
	const args = parseArgs(process.argv.slice(2));
	const manifest = JSON.parse(readFileSync(args.manifest, "utf8"));
	const prompt = readFileSync(manifest.prompt_path, "utf8");
	const reports = [];

	const registry = createRegistry();
	registry.install(jobscanExtension(manifest));
	const browse = browseExtension(manifest);
	if (browse) registry.install(browse);
	registry.install(auditExtension(manifest));

	const storage = await openNodeSqliteStorage(manifest.db_path);
	const harness = await Harness.open(
		storage,
		{
			models: buildModels(manifest),
			registry,
			onReport: (report) => reports.push({ kind: report.kind, reason: report.reason ?? null }),
		},
		context,
	);
	harness.resume();

	// Pin the apply task's browse session before the model sees any tool: the
	// allowlist comes from the queue row, not from the model.
	if (manifest.browse && manifest.browse.enabled && manifest.browse.pinned && manifest.browse.allowed_origins?.length) {
		const origins = manifest.browse.allowed_origins;
		const raw = await runCommand(manifest.node_bin, [manifest.browse.cli, "session", "new", manifest.browse.session, ...origins.flatMap((o) => ["--allow-origin", o])], {
			timeoutMs: 30_000,
			env: process.env,
			cwd: manifest.root,
			maxBuffer: 4 * 1024 * 1024,
		});
		if (raw.error) {
			// An existing session is fine (same deterministic name, same origins);
			// only re-assert the allowlist so a stale session cannot drift.
			await runCommand(manifest.node_bin, [manifest.browse.cli, "session", "allow", ...origins, "--session", manifest.browse.session, "--json"], {
				timeoutMs: 30_000,
				env: process.env,
				cwd: manifest.root,
				maxBuffer: 4 * 1024 * 1024,
			});
		}
	}

	try {
		let conversation = null;
		if (manifest.conversation_id) {
			conversation = await harness.conversation(manifest.conversation_id, context);
		}
		if (!conversation) {
			conversation = await harness.createConversation(
				{
					ownership: { kind: "ownerless" },
					agent: { model: { provider: manifest.model.provider, modelId: manifest.model.model_id } },
				},
				context,
			);
		} else {
			// Keep a resumed conversation on the currently configured model.
			await conversation.configure({ model: { provider: manifest.model.provider, modelId: manifest.model.model_id } }, context);
		}

		const submission = await conversation.submit({ type: "input", content: prompt, requestId: manifest.request_id }, context);
		const settled = await submission.wait(context);
		if (settled.status !== "done") {
			fail(`turn did not complete: ${settled.reason ?? "unanswered"}${settled.detail ? ` (${JSON.stringify(settled.detail).slice(0, 400)})` : ""}`, {
				session_id: conversation.id,
				reports,
			});
			return;
		}

		const page = await conversation.entries({ order: "descending" }, 40, undefined, context);
		const answerEntry = (page.items ?? []).find((entry) => entry.id === settled.answer);
		const finalText = (answerEntry?.model ?? [])
			.filter((message) => message && Array.isArray(message.content))
			.flatMap((message) => message.content)
			.filter((block) => block && block.type === "text")
			.map((block) => block.text)
			.join("\n");

		let cost = 0;
		let inputTokens = 0;
		let outputTokens = 0;
		try {
			const usageState = await harness.snapshot(UsageDoc, conversation.id, context);
			for (const usage of Object.values(usageState?.models ?? {})) {
				inputTokens += Number(usage?.input ?? 0);
				outputTokens += Number(usage?.output ?? 0);
				cost += Number(usage?.cost?.total ?? 0);
			}
		} catch {
			/* usage is telemetry, never a gate */
		}

		const result = {
			ok: true,
			session_id: conversation.id,
			final_text: finalText,
			cost,
			input_tokens: inputTokens,
			output_tokens: outputTokens,
			reports,
		};
		writeFileSync(resolve(manifest.run_dir, "durable-result.json"), JSON.stringify(result, null, 2) + "\n");
		process.stdout.write(JSON.stringify(result) + "\n");
	} finally {
		try {
			await harness.close(context);
		} catch {
			/* closing must never mask the turn's result */
		}
	}
}

main().catch((error) => {
	fail(error && error.stack ? error.stack.split("\n", 2).join(" ") : String(error));
});
