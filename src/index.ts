import { randomUUID } from "node:crypto";
import type { ExtensionAPI, ToolDefinition } from "@earendil-works/pi-coding-agent";
import { Text } from "@earendil-works/pi-tui";
import { Type } from "typebox";
import { recorder } from "./metrics.ts";
import { investigate } from "./scout.ts";

export default function (pi: ExtensionAPI) {
  let metrics = recorder(randomUUID());
  let start = 0;
  let status = "failed";
  pi.on("agent_start", () => {
    if (start) return;
    metrics = recorder(process.env.PI_SCOUT_RUN_ID || randomUUID());
    start = Date.now();
    status = "failed";
  });
  pi.on("message_end", ({ message }) => {
    if (message.role !== "assistant") return;
    metrics.usage(message);
    status = message.stopReason === "stop" ? "completed" : "failed";
  });
  pi.on("agent_settled", ({ aborted }) => {
    if (!start) return;
    metrics.log({ event: "run", status: aborted ? "cancelled" : status, duration_ms: Date.now() - start });
    start = 0;
  });

  if (process.env.PI_SCOUT_BASELINE === "1") return;
  pi.registerTool(scoutTool(() => metrics));
}

export function scoutTool(getMetrics: () => ReturnType<typeof recorder>, tools?: ToolDefinition[]) {
  const parameters = Type.Object({ task: Type.String({ minLength: 1 }) });
  return {
    name: "scout", label: "Scout", executionMode: "sequential",
    description: "Delegate substantial read-only codebase exploration to a fast local agent. Returns compressed findings with file and line references. Use for investigations spanning multiple files, tracing execution paths, locating relevant implementation and tests, or gathering context before making changes. Prefer direct tools for trivial lookups.",
    parameters,
    async execute(_id, { task }, signal, update, ctx) {
      update?.({ content: [{ type: "text", text: "Investigating…" }], details: { duration_ms: 0 } });
      const { text, ...details } = await investigate(task, ctx.cwd, signal, getMetrics(), undefined, tools);
      if (details.status !== "completed") throw new Error(`${text} (${(details.duration_ms / 1000).toFixed(1)}s)`);
      return { content: [{ type: "text", text }], details };
    },
    renderResult(result, { expanded, isPartial }, theme) {
      const first = result.content[0];
      const text = first?.type === "text" ? first.text : "";
      if (isPartial || !result.details) return new Text(text, 0, 0);
      const seconds = (result.details.duration_ms / 1000).toFixed(1);
      return new Text(theme.fg("muted", `Completed in ${seconds}s`) + "\n" +
        (expanded || text.length <= 240 ? text : text.slice(0, 240) + "…"), 0, 0);
    },
  } satisfies ToolDefinition<typeof parameters, { duration_ms: number }>;
}
