import { randomUUID } from "node:crypto";
import type { AssistantMessage } from "@earendil-works/pi-ai";
import {
  createAgentSession, createExtensionRuntime, getAgentDir, loadProjectContextFiles,
  ModelRuntime, SessionManager, SettingsManager, type ResourceLoader, type ToolDefinition,
} from "@earendil-works/pi-coding-agent";
import type { recorder } from "./metrics.ts";

const instructions = `You are a read-only codebase exploration agent. Investigate the assigned question using read, grep, find and ls.
Return concise, evidence-backed findings another coding agent can act on without repeating the investigation.
Include relevant paths, line ranges, execution paths, invariants and uncertainties. Distinguish observations from inference.
Do not modify files or speculate beyond the evidence. Target 500–1000 tokens or less.`;

export function resources(cwd: string, isolated = false): ResourceLoader {
  const agentsFiles = isolated ? [] : loadProjectContextFiles({ cwd, agentDir: getAgentDir() });
  return {
    getExtensions: () => ({ extensions: [], errors: [], runtime: createExtensionRuntime() }),
    getSkills: () => ({ skills: [], diagnostics: [] }),
    getPrompts: () => ({ prompts: [], diagnostics: [] }),
    getThemes: () => ({ themes: [], diagnostics: [] }),
    getAgentsFiles: () => ({ agentsFiles }),
    getSystemPrompt: () => instructions,
    getSystemPromptSource: () => undefined,
    getAppendSystemPrompt: () => [],
    getAppendSystemPromptSources: () => [],
    extendResources() {}, async reload() {},
  };
}

export function limit(text: string) {
  const bytes = Buffer.from(text);
  if (bytes.length <= 8192) return text;
  const suffix = "\n[Scout findings truncated at 8 KiB]";
  let end = 8192 - Buffer.byteLength(suffix);
  while ((bytes[end] & 0xc0) === 0x80) end--;
  return bytes.toString("utf8", 0, end) + suffix;
}

export async function createWorker(runtime: ModelRuntime, cwd: string, customTools?: ToolDefinition[]) {
  const name = process.env.PI_SCOUT_MODEL || "basalt/qwen4";
  const slash = name.indexOf("/");
  const model = runtime.getModel(name.slice(0, slash), name.slice(slash + 1));
  if (!model || slash < 1) throw new Error("Unknown PI_SCOUT_MODEL");
  const worker = await createAgentSession({
    customTools,
    cwd, modelRuntime: runtime, model, thinkingLevel: "off",
    resourceLoader: resources(cwd, !!customTools), tools: ["read", "grep", "find", "ls"],
    sessionManager: SessionManager.inMemory(cwd),
    settingsManager: SettingsManager.inMemory({
      retry: { enabled: false, provider: { maxRetries: 0 } },
      compaction: { enabled: false }, cacheWarming: "off",
    }),
  });
  if (customTools && worker.session.getAllTools().some(t => !customTools.includes(worker.session.getToolDefinition(t.name)!))) {
    worker.session.dispose();
    throw new Error("Unexpected worker tools");
  }
  return worker;
}

export async function investigate(task: string, cwd: string, signal: AbortSignal | undefined,
  metrics: ReturnType<typeof recorder>, timeout = 180_000, tools?: ToolDefinition[]) {
  const scout_id = randomUUID();
  const start = Date.now();
  const deadline = AbortSignal.timeout(timeout);
  const stop = signal ? AbortSignal.any([signal, deadline]) : deadline;
  let tool_calls = 0;
  let status = "failed";
  let text = "Scout could not start or complete the investigation.";
  let runtime: ModelRuntime | undefined;
  let session: Awaited<ReturnType<typeof createAgentSession>>["session"] | undefined;
  const cancel = () => { void session?.abort(); };
  try {
    stop.throwIfAborted();
    runtime = await ModelRuntime.create();
    ({ session } = await createWorker(runtime, cwd, tools));
    let last: AssistantMessage | undefined;
    session.subscribe(event => {
      if (event.type === "tool_execution_start") tool_calls++;
      if (event.type === "message_end" && event.message.role === "assistant") {
        last = event.message;
        metrics.usage(last, scout_id);
      }
    });
    stop.throwIfAborted();
    stop.addEventListener("abort", cancel, { once: true });
    await session.prompt(task, { expandPromptTemplates: false });
    if (last?.stopReason === "stop") {
      const answer = last.content.filter(c => c.type === "text").map(c => c.text).join("\n").trim();
      if (answer) {
        text = limit(answer);
        status = "completed";
      }
    }
  } catch (error) {
    if (error instanceof Error && error.message === "Unknown PI_SCOUT_MODEL") text = error.message;
  } finally {
    stop.removeEventListener("abort", cancel);
    session?.dispose();
    await runtime?.dispose();
  }
  if (stop.aborted) {
    status = stop.reason === deadline.reason && deadline.aborted ? "timeout" : "cancelled";
    text = status === "timeout" ? "Scout timed out." : "Scout cancelled.";
  }
  const duration_ms = Date.now() - start;
  metrics.log({ event: "scout", scout_id, status, duration_ms, tool_calls, result_bytes: Buffer.byteLength(text) });
  return { text, status, duration_ms };
}
