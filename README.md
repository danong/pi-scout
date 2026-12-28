# pi-scout

Give Pi one optional tool, `scout({task})`, for local read-only exploration. Can delegating investigations reduce frontier cost per accepted engineering task without degrading outcomes?

## Use in Pi

With Pi 1.12.0 and Node 24, from this checkout run

```sh
pi --list-models basalt
pi install "$PWD"
pi --model openai-codex/gpt-6-luna
```

Restart existing sessions, or try `pi -e "$PWD"` without installing. Pi chooses whether to delegate. Ask it to trace a feature across implementation and tests. Include `scout` in any explicit tool allowlist.

`PI_SCOUT_MODEL` defaults to `basalt/qwen4`. Configure that provider in Pi's `~/.pi/agent/models.json` for local or remote inference. `PI_SCOUT_BASELINE=1` enables metrics alone. Each scout gets a fresh in-memory SDK session in the current working copy, Pi repository instructions and only read, grep, find and ls. No parent history, extensions or automatic retries. Calls run sequentially, support cancellation and time out after 180 seconds. Only final findings return, capped at 8 KiB with a truncation notice.

**Ordinary interactive scout tools have no filesystem sandbox.** They can read other accessible files. Retrieved content goes to the configured model. Use trusted repositories and providers.

## Automated engineering benchmark

Run on this Linux/WSL setup with Git, mise, uv, Node 24, Pi's installed fd, Linux user namespaces and bubblewrap. The offline workspace uses Ubuntu's system Node 22, Python 3 with pytest and Click, GCC/G++, ripgrep and system node-semver 7.6.1. Sign into Pi's OpenAI Codex provider for solver and review access. No extension installation is needed for evaluation.

```sh
npm ci
mise run check
mise run eval-validate
mise run eval --task E01 --mode local
mise run eval --frontier openai-codex/gpt-6-luna --task E01
mise run eval --frontier openai-codex/gpt-6-luna
mise run eval --resume eval/results/EXPERIMENT
mise run report eval/results/EXPERIMENT
```

Use the experiment directory printed at startup. Repeat `--task` or `--mode` to select subsets. **Even local mode sends passing patches and public context to Astra.** Validation is inference-free. It clones five public repositories into ignored `eval/cache/`, installs freezegun there, and checks eight tasks. Each base must pass original regression tests and fail the updated upstream tests for the specified reason. Applying the pinned reference production changes must pass both. The same command runs twice with different protected fixtures. The Node cases use built-in assertions over upstream cases. See [tasks.json](eval/tasks.json) for immutable revisions, prompts, allowed production paths, test files, commands, expected failures and review context. Follow that format for additional public tasks and rerun validation. Keep private material out of the manifest.

### Execution and privacy

Each randomized task runs sequentially in randomized mode order. Baseline and hybrid use the same frontier model at medium effort. Only hybrid has scout. Local uses `basalt/qwen4` with thinking off. Each solver gets a fresh Pi SDK session, task, existing regression command and Git archive of the base. No history, other answers or acceptance files from the future commit. Only trusted host code handles inference. Pi's actual coding tools execute in separate offline bubblewrap namespaces with cleared environments, private processes and fresh temporary storage. The primary sees a writable /work, scout sees it read-only. The runner checks the tool registry and requires bubblewrap. It mounts system tools and SDK dependencies read-only, overlaying the SDK's newer semver with the older system copy.

Verification copies only allowed source edits onto a clean base and mounts it read-only. Changes outside scope, symlink replacements, empty submissions and diffs over 24,000 characters fail integrity. Tests are targeted. Namespaces cannot prevent every form of resource exhaustion or in-process test evasion. Run only trusted manifests on this machine. Never publish the cache or results.

Solver, verification and review limits are 120, 30 and 90 seconds. Target 20 minutes for 24 attempts, hard stop at 75 minutes after setup. Resume skips recorded attempts, including failures and interrupted calls. No automatic retries. The original task definitions must match. Results include run metadata, answers, patches, test logs and review findings.

### Review and interpretation

Only passing submissions reach one tool-free `openai-codex/gpt-6.3-astra` batch per task at medium effort. Random IDs hide configuration. Scores range from 1 to 5. Material defects reject a patch. Missing or invalid decisions remain unresolved. Successful batches are cached locally by rubric, inputs, model and effort.

Compare **total frontier solver cost / accepted tasks** including failures, delegation overhead and repeated investigation. Review cost is separate. Local inference has no frontier solver cost. The report flags cost increases, lower scores, latency over 2× baseline, large scout time shares and files read by both agents. Shared paths are a clue, not proof of duplication. Shell reads are invisible to this heuristic. Look for at least 30% savings, no extra failures or material quality regressions and median hybrid latency at most 2× baseline. Eight tasks give directional evidence only.

## Accounting

Interactive metrics append to `~/.pi/agent/pi-scout/metrics.jsonl` by default. Override with `PI_SCOUT_DIR`. Evaluation sets that and `PI_SCOUT_RUN_ID` per attempt. Metrics contain IDs, model, status, timing, tool counts, result sizes and usage, never prompts or source. Pi's ordinary session storage is separate.

One assistant `message_end` contributes one usage event. Pi's OpenAI input excludes cached tokens. Output includes reasoning, and cache writes include one-hour writes. Missing cache counters may appear as zero. Ambiguous reasoning zeros are retained raw and reported as unknown. Provider totals or Pi catalog prices give an API-equivalent proxy, not subscription quota. Hidden HTTP work and interrupted requests may be unobservable. Unknown totals appear as `?` with observed solver subtotals where available.
