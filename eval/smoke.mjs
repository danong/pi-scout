// Explicit local integration check. Run with Node 24 and Pi dev dependencies.
import assert from "node:assert/strict";
import { ModelRuntime } from "@earendil-works/pi-coding-agent";
import { createWorker, investigate, limit } from "../src/scout.ts";

const result = limit("🔭".repeat(3000));
assert(Buffer.byteLength(result) <= 8192 && !result.includes("�") && result.includes("truncated"));

const runtime = await ModelRuntime.create();
const { session } = await createWorker(runtime, process.cwd());
try {
  assert.deepEqual(session.getActiveToolNames().sort(), ["find", "grep", "ls", "read"]);
  assert.equal(session.sessionManager.getSessionFile(), undefined);
  assert.equal(session.messages.length, 0);
  assert(session.systemPrompt.includes("read-only codebase exploration"));
} finally {
  session.dispose();
  await runtime.dispose();
}

const metrics = { log: console.log, usage: m => console.log(m.provider, m.model, m.stopReason) };
for (const status of ["timeout", "cancelled"]) {
  const controller = new AbortController();
  if (status === "cancelled") setTimeout(() => controller.abort(), 1000);
  const run = await investigate("Read every source file under src and explain each in detail.",
    process.cwd(), controller.signal, metrics, status === "timeout" ? 1000 : 15000);
  assert.equal(run.status, status);
  assert(run.duration_ms < 5000);
}
