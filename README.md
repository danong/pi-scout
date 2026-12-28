# pi-scout

Give Pi one optional tool, `scout({ task: string })`, for tracing code across files. The experiment asks whether a local investigator can cut total frontier API-equivalent cost by at least 30% while preserving accuracy. Count the parent's entire run, including delegation, review and repeated searches.

## Install

Tested with the **@earendil-works Pi 1.12.0** CLI and Node 24 on Linux. Pi supplies the runtime imports. From this checkout run

```sh
pi --list-models basalt
pi install "$PWD"
pi --model openai-codex/gpt-6-luna
```

Restart existing sessions. For a one-off trial before installation use `pi -e "$PWD"`. Once hosted, the same package works with Pi's Git source syntax, e.g. `pi install git:github.com/OWNER/pi-scout`. No build step is needed.

Ask Pi to trace a feature or locate relevant tests. Pi chooses when to delegate. For an explicit check, ask “Use scout to trace rack refill through implementation and tests, then verify the fallback.” Expand the tool result in Pi for full findings. If using an explicit `--tools` allowlist, include `scout`.

The worker defaults to `basalt/qwen4`. Pi resolves provider `basalt` and model ID `qwen4` from its own agent configuration (normally `~/.pi/agent/models.json`). Change the endpoint there for remote Basalt. Use a model available without provider extensions. No credentials belong in this repo.

```sh
PI_SCOUT_MODEL=basalt/qwen4 pi --model openai-codex/gpt-6-luna
PI_SCOUT_BASELINE=1 pi --model openai-codex/gpt-6-luna
```

Baseline registers only the metrics hooks. The normal parent keeps its own tools and permissions.

## Execution and boundaries

The official subprocess subagent example uses JSON events. The SDK gives us the same message and tool events directly, an abortable session, and explicit control over resource loading and retries. Each invocation uses a fresh in-memory session in the parent's working directory, including uncommitted files. It receives the task, short instructions and Pi context files. No parent history, other extensions, skills, prompt templates, compaction or worker retries. Pi schedules scout calls sequentially. Escape requests cancellation. The 180-second deadline uses the same SDK abort path. Provider-side compute may take longer to stop.

Only `read`, `grep`, `find` and `ls` are enabled. **This is no filesystem sandbox.** Tools can read accessible paths outside the checkout. Repository instructions and files can contain prompt injections. Model inputs, including retrieved source, go to the configured inference provider. Tools always run on the Pi host. There is no repository sync. Only the final text goes back to the parent, targeting 500–1,000 tokens with a marked UTF-8-safe 8 KiB cap. Check critical references yourself.

## Metrics

Each interactive agent run gets a UUID from start to settlement. Local append-only records go to `~/.pi/agent/pi-scout/metrics.jsonl` by default, relative to Pi's agent directory. Override the containing directory with `PI_SCOUT_DIR`. The runner sets that and `PI_SCOUT_RUN_ID` per process. No prompt, file content, conversation, credentials or environment dump goes into metrics. Pi's ordinary parent session storage is separate.

- `usage` records one assistant `message_end` per visible request, including terminal errors when emitted. It carries run and optional scout IDs, role, provider, model, stop reason, Pi token counters and USD cost. No recounting at turn or run end.
- `scout` records status, elapsed milliseconds, tool calls and returned byte size.
- `run` records status and elapsed milliseconds. Evaluation latency includes Pi process startup and shutdown and excludes snapshot preparation.

Pi's OpenAI adapters subtract cache reads and writes from input. Reasoning is included in output and one-hour writes are included in cache writes. Never add those subsets twice. Pi can collapse missing cache counters to zero. Its OpenAI adapters also default absent reasoning to zero, so we keep `pi_reasoning` and report ambiguous reasoning as null. All-zero usage placeholders and unpriced catalog totals become unknown. A provider-reported zero cost is retained. `billed` indicates a provider total, otherwise Pi uses its model catalog. These prices are a proxy for consumption. They cannot measure subscription quota. Hidden HTTP retries, auxiliary requests outside assistant events and in-flight requests lost on interruption may be unobservable.

## Run the experiment

Development uses npm for type checking and mise with uv for standard-library Python. From this directory run

```sh
mise trust
mise install
npm ci --ignore-scripts
mise run check
mise run eval --mode local --task E01
```

Optional `node eval/smoke.mjs` checks worker isolation and interrupts two live local requests. The offline checks use a synthetic grading fixture.

The included [manifest](eval/tasks.example.json) has eight investigations checked against one WordCraft commit. It assumes a local Git repository at `~/projects/wordcraft`. Edit the path for another machine. To add tasks, copy the manifest, use a full commit hash available in the local Git store, and give each task a unique ID, prompt and independently verified required checks. Individual tasks may override repo and commit. Pass `--manifest path.json`. Only the prompt is sent. Keep checks and prior answers outside the evaluated tree.

```sh
# One task in all three modes
mise run eval --frontier openai-codex/gpt-6-luna --task E01

# All eight tasks in all three modes, when ready to spend frontier quota
mise run eval --frontier openai-codex/gpt-6-luna

# Use the experiment directory printed by the runner
mise run grade eval/results/EXPERIMENT
mise run report eval/results/EXPERIMENT
```

Repeat `--task` or `--mode baseline --mode hybrid` to select subsets. Frontier modes require an explicit provider/model. Baseline and hybrid share `--thinking medium` by default. Hybrid alone offers scout. Local uses `--local basalt/qwen4` with thinking off and no scout. The same local selection feeds hybrid workers. All modes get the same four ordinary read tools, fresh processes, no saved sessions and a `--timeout 300` second limit. Order is shuffled per task. No automatic rerun of failed attempts.

The runner extracts a fresh `git archive` per attempt, without Git history, submodule contents or uncommitted changes. Use trusted, self-contained snapshots. File content, mode and link fingerprints detect lasting changes within the snapshot. The runner saves the manifest, Pi version, per-run metadata, tool names, metrics, final answer and stderr under ignored `eval/results/`. Treat diagnostics and answers as potentially sensitive. The JSON event stream is temporary.

## Grade and interpret

Grade against the pinned tree, e.g. `git -C ~/projects/wordcraft show COMMIT:src/session.gd | nl -ba`. Grading shuffles candidates and hides model and mode, though answer style can give clues. Resume with the same command. Each judgment is appended to `grades.jsonl` by run ID. Passing requires completed execution, every check and no material factual error.

The report includes all attempts. Unknown totals, incomplete grading and undefined ratios show `?`. A known cost subtotal can help diagnose interrupted runs but is excluded from savings calculations when accounting is incomplete. Cost per pass divides all frontier spend by accepted tasks. Paired savings compare sums for shared task IDs. Quality compares pass, absence of material error, then checks met. Inspect regressions, latency over 2×, hybrid non-use and successful local answers. Compare primary tool sequences and request counts with scout durations and result sizes for evidence of duplicated work.

Targets are at least 30% paired frontier savings, no newly failed tasks, no increase in material errors, median latency at most twice baseline and zero snapshot changes. Review individual grades even when aggregate counts match. Provider cache warmth, varying model behavior and eight related tasks limit generalization. These exploration runs cannot establish savings on implementation work.
