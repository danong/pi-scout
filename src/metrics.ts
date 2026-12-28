import { appendFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import type { AssistantMessage } from "@earendil-works/pi-ai";
import { getAgentDir } from "@earendil-works/pi-coding-agent";

export function recorder(run_id: string) {
  const dir = process.env.PI_SCOUT_DIR || join(getAgentDir(), "pi-scout");
  let warned = false;
  function log(fields: object) {
    try {
      mkdirSync(dir, { recursive: true, mode: 0o700 });
      appendFileSync(join(dir, "metrics.jsonl"), JSON.stringify({ run_id, ...fields }) + "\n", { mode: 0o600 });
    } catch {
      if (!warned) console.error("pi-scout could not append metrics");
      warned = true;
    }
  }

  function usage(m: AssistantMessage, scout_id: string | null = null) {
    // Pi initializes counters to zero even when the provider never sends usage.
    const u = m.usage;
    const known = u && (u.input || u.output || u.cacheRead || u.cacheWrite);
    // Both OpenAI adapters coalesce missing reasoning breakdowns to zero.
    const ambiguous = m.api.startsWith("openai-") && u?.reasoning === 0;
    log({
      event: "usage", scout_id, role: scout_id ? "scout" : "primary",
      provider: m.provider, model: m.model, stop: m.stopReason,
      input: known ? u.input : null, output: known ? u.output : null,
      cache_read: known ? u.cacheRead : null, cache_write: known ? u.cacheWrite : null,
      cache_write_1h: u?.cacheWrite1h ?? null,
      reasoning: ambiguous ? null : u?.reasoning ?? null, pi_reasoning: u?.reasoning ?? null,
      cost_usd: u?.cost?.totalFromProvider || u?.cost?.total > 0 ? u.cost.total : null,
      billed: u?.cost?.totalFromProvider ?? false,
    });
  }
  return { log, usage };
}
