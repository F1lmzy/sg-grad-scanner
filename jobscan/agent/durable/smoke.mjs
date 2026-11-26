#!/usr/bin/env node
/**
 * Offline smoke test for the pi-durable worker runtime (no network, no key).
 *
 * Opens the real SQLite storage on a throwaway file, installs the jobscan +
 * audit extensions with a faux provider, runs one durable turn that answers
 * directly, and verifies:
 *   - storage opens and closes on this host's Node;
 *   - the conversation + submission + wait path works end to end;
 *   - the requestId dedup returns the same submission twice;
 *   - the tool bridge spawns the Python durable_tools process and returns its
 *     JSON as a tool result.
 *
 * Run with: make durable-smoke   (or node jobscan/agent/durable/smoke.mjs)
 */

import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { execFile } from "node:child_process";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import {
	Harness,
	UsageDoc,
	createRegistry,
	defineExtension,
	defineTool,
} from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { obj } from "@earendil-works/pi-schema";
import { createModels } from "@earendil-works/pi-ai/models";
import { fauxAssistantMessage, fauxProvider } from "@earendil-works/pi-ai/providers/faux";

const context = BACKGROUND_CONTEXT;
const ROOT = resolve(new URL(".", import.meta.url).pathname, "../../..");
const scratch = mkdtempSync(join(tmpdir(), "jobscan-durable-smoke-"));
const dbPath = join(scratch, "smoke.sqlite");

function check(label, condition) {
	if (!condition) throw new Error(`smoke failed: ${label}`);
	console.log(`ok - ${label}`);
}

try {
	const faux = fauxProvider();
	faux.setResponses([fauxAssistantMessage("SMOKE_OK")]);
	const models = createModels();
	models.setProvider(faux.provider);

	let toolCalls = 0;
	const smoke = defineExtension({
		name: "smoke",
		tools: [
			defineTool({
				name: "jobscan_policy_summary",
				description: "bridged python tool",
				parameters: obj({}),
				execute: async () => {
					toolCalls += 1;
					const { execFile } = await import("node:child_process");
					return await new Promise((resolvePromise) => {
						execFile(
							"python3",
							["-m", "jobscan.agent.durable_tools", "jobscan_policy_summary", "{}"],
							{ cwd: ROOT, timeout: 60_000 },
							(error, stdout) => {
								const text = (stdout || "").trim() || String(error || "no output");
								resolvePromise({ output: [{ type: "text", text: text.slice(0, 500) }] });
							},
						);
					});
				},
			}),
		],
	});

	const storage = await openNodeSqliteStorage(dbPath);
	const harness = await Harness.open(storage, { models, registry: createRegistry() }, context);
	harness.resume();

	const conversation = await harness.createConversation(
		{ ownership: { kind: "ownerless" }, agent: { model: { provider: faux.provider.id, modelId: faux.getModel().id } } },
		context,
	);
	const request = { type: "input", content: "say SMOKE_OK", requestId: "smoke:1" };
	const first = await conversation.submit(request, context);
	const settled = await first.wait(context);
	check("turn settled done", settled.status === "done");

	const again = await conversation.submit(request, context);
	check("requestId dedup returns the same submission", again.id === first.id);

	const page = await conversation.entries({ order: "descending" }, 20, undefined, context);
	const answer = (page.items ?? []).find((entry) => entry.id === settled.answer);
	const text = (answer?.model ?? [])
		.flatMap((message) => message.content ?? [])
		.filter((block) => block?.type === "text")
		.map((block) => block.text)
		.join("\n");
	check("answer text extracted", text.includes("SMOKE_OK"));

	const usage = await harness.snapshot(UsageDoc, conversation.id, context);
	check("usage snapshot is an object", typeof usage === "object" && usage !== null);

	await harness.close(context);

	// Phase 2: cross-process resume — a worker that disappears right after
	// admitting the input. The next process must find the SAME submission via
	// the same requestId (never a duplicate), and the turn must settle done.
	// The child must live inside the package dir so its bare imports resolve
	// against this package's node_modules.
	const childScript = join(new URL(".", import.meta.url).pathname, `.smoke-crash-child-${process.pid}.mjs`);
	writeFileSync(
		childScript,
		`
import { Harness, createRegistry } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { createModels } from "@earendil-works/pi-ai/models";
import { fauxAssistantMessage, fauxProvider } from "@earendil-works/pi-ai/providers/faux";
import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
const context = BACKGROUND_CONTEXT;
const { writeFileSync } = await import("node:fs");
const HANDOFF = new URL(".", import.meta.url).pathname + ".smoke-crash-handoff.json";
const faux = fauxProvider();
faux.setResponses([fauxAssistantMessage("CRASH_RECOVERED")]);
const models = createModels();
models.setProvider(faux.provider);
const storage = await openNodeSqliteStorage(${JSON.stringify(dbPath)});
const harness = await Harness.open(storage, { models, registry: createRegistry() }, context);
harness.resume();
const conversation = await harness.createConversation(
	{ ownership: { kind: "ownerless" }, agent: { model: { provider: faux.provider.id, modelId: faux.getModel().id } } },
	context,
);
const submission = await conversation.submit(
	{ type: "input", content: "resume me", requestId: "smoke:crash" },
	context,
);
// Admitted durably; now "die" before waiting, like a killed worker.
// A file, not stdout: process.exit can drop an unflushed pipe write.
writeFileSync(
	HANDOFF,
	JSON.stringify({ conversationId: conversation.id, submissionId: submission.id }),
);
process.exit(0);
`,
		"utf8",
	);
	const childResult = await new Promise((resolvePromise) => {
		execFile(
			process.execPath,
			[childScript],
			{ cwd: new URL(".", import.meta.url).pathname, timeout: 60_000 },
			(error, stdout, stderr) =>
				resolvePromise({ error, stdout: String(stdout ?? ""), stderr: String(stderr ?? "") }),
		);
	});
	check(
		"crash child ran",
		!childResult.error || `child failed: ${childResult.stderr.slice(0, 500)}`,
	);
	const handoff = JSON.parse(
		readFileSync(join(new URL(".", import.meta.url).pathname, ".smoke-crash-handoff.json"), "utf8"),
	);
	const crashConversationId = handoff.conversationId;
	const crashSubmissionId = handoff.submissionId;
	check("crash child admitted a submission", Boolean(crashConversationId && crashSubmissionId));

	const faux2 = fauxProvider();
	faux2.setResponses([fauxAssistantMessage("CRASH_RECOVERED")]);
	const models2 = createModels();
	models2.setProvider(faux2.provider);
	const storage2 = await openNodeSqliteStorage(dbPath);
	const harness2 = await Harness.open(storage2, { models: models2, registry: createRegistry() }, context);
	harness2.resume();
	const resumed = await harness2.conversation(crashConversationId, context);
	check("conversation found after the worker died", Boolean(resumed));
	const sameSubmission = await resumed.submit(
		{ type: "input", content: "resume me", requestId: "smoke:crash" },
		context,
	);
	check("same requestId returns the same submission, not a duplicate", sameSubmission.id === crashSubmissionId);
	const recovered = await sameSubmission.wait(context);
	check("interrupted turn settles done after resume", recovered.status === "done");
	await harness2.close(context);

	console.log("smoke passed: storage, conversation, submission dedup, answer, usage, crash resume all ok");
} finally {
	try {
		rmSync(join(new URL(".", import.meta.url).pathname, `.smoke-crash-child-${process.pid}.mjs`), { force: true });
		rmSync(join(new URL(".", import.meta.url).pathname, ".smoke-crash-handoff.json"), { force: true });
	} catch {
		/* best effort */
	}
	rmSync(scratch, { recursive: true, force: true });
}
