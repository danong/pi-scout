"""Sequential coding benchmark. Resume a saved plan without repeating attempts."""

import argparse
import difflib
import json
import os
import random
import signal
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from verify import HERE, TASKS, setup, snapshot, verify

MODES = ["baseline", "hybrid", "local"]


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n")
    tmp.replace(path)


def invoke(folder, model, thinking, mode, prompt, timeout, tree=None):
    folder.mkdir(parents=True)
    info = dict(
        run_id=uuid.uuid4().hex,
        mode=mode,
        model=model,
        thinking=thinking,
        status="interrupted",
        tools=[],
        requests=0,
        seconds=0,
        overlap=[],
    )
    save(folder / "run.json", info)
    env = dict(
        os.environ,
        PI_SCOUT_DIR=str(folder),
        PI_SCOUT_RUN_ID=info["run_id"],
        PI_SCOUT_MODEL="basalt/qwen4",
    )
    payload = dict(model=model, thinking=thinking, mode=mode, prompt=prompt, tree=str(tree))
    start = time.monotonic()
    with (
        tempfile.TemporaryDirectory() as empty,
        (folder / "stderr.log").open("wb") as err,
        tempfile.TemporaryFile() as out,
    ):
        try:
            proc = subprocess.run(
                ["node", HERE / "agent.mjs"],
                input=json.dumps(payload).encode(),
                env=env,
                cwd=empty,
                stdout=out,
                stderr=err,
                timeout=timeout,
            )
            info["status"] = "infra" if proc.returncode else "failed"
        except subprocess.TimeoutExpired:
            info["status"] = "timeout"
        info["seconds"] = round(time.monotonic() - start, 3)
        out.seek(0)
        paths = set()
        last = {}
        for line in out:
            if not line.endswith(b"\n"):
                break
            e = json.loads(line)
            if "tool" in e:
                info["tools"].append(e["tool"])
            if "path" in e:
                path = os.path.normpath(e["path"]).removeprefix("/work/")
                if e["worker"]:
                    paths.add(path)
                elif path in paths and path != ".":
                    info["overlap"].append(path)
            if "status" in e:
                last = e
                info["requests"] += 1
        if info["status"] == "failed" and last:
            info["status"] = "infra" if last.get("error") else last["status"]
        info["error"] = last.get("error")
        (folder / "answer.md").write_text(last.get("text", ""))
    info["delegated"] = "scout" in info["tools"]
    return info


def inventory(tree):
    # Never follow candidate symlinks or open special files on the host.
    entries = {}
    for p in tree.rglob("*"):
        name = str(p.relative_to(tree))
        if p.is_symlink():
            entries[name] = ("link", os.readlink(p))
        elif p.is_file():
            st = p.stat()
            if st.st_nlink != 1 or st.st_size > 2_000_000:
                raise ValueError(name)
            entries[name] = (st.st_mode, p.read_bytes())
        elif not p.is_dir():
            raise ValueError(name)
    return entries


def extract(t, tree, clean):
    base, edited = inventory(clean), inventory(tree)
    changed = {k for k in base.keys() | edited.keys() if base.get(k) != edited.get(k)}
    allowed = {
        str(p.relative_to(clean))
        for pattern in t["files"]
        for p in clean.glob(pattern)
        if p.is_file() and not p.is_symlink()
    }
    if not changed or not changed <= allowed:
        raise ValueError(f"Unexpected changes: {sorted(changed)}")
    patch = ""
    for name in sorted(changed):
        if name not in edited or edited[name][0] != base[name][0]:
            raise ValueError(name)
        old, new = base[name][1], edited[name][1]
        if b"\0" in new:
            raise ValueError(name)
        lines = difflib.unified_diff(
            old.decode().splitlines(True), new.decode().splitlines(True), "a/" + name, "b/" + name, n=6
        )
        patch += "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines
        )
        (clean / name).write_bytes(new)
    if len(patch) > 24000:
        raise ValueError("Diff exceeds review budget")
    return patch


def solve(t, mode, folder, frontier, remaining):
    prompt = (
        t["prompt"]
        + "\nUse relative paths under /work (no Git history or network). Aim to finish in 40 seconds. "
        "Only edit existing production source. Tests, fixtures and expected outputs are protected. "
        "Leave no generated files. Each tool call has a fresh /tmp. Run the targeted check once, "
        "then finish with one sentence. "
        "Existing regression command: " + t["command"]
    )
    with tempfile.TemporaryDirectory() as tmp:
        tree, clean = Path(tmp) / "candidate", Path(tmp) / "clean"
        snapshot(t, tree)
        snapshot(t, clean)
        local = mode == "local"
        info = invoke(
            folder,
            "basalt/qwen4" if local else frontier,
            "off" if local else "medium",
            mode,
            prompt,
            min(120, remaining()),
            tree,
        )
        if info["status"] == "completed":
            try:
                patch = extract(t, tree, clean)
                (folder / "candidate.diff").write_text(patch)
                info.update(verify(t, clean, folder, min(30, remaining())))
                info["status"] = "eligible" if info["regression"] and info["hidden"] else "rejected"
            except ValueError as e:
                info.update(status="integrity", error=str(e))
            except (OSError, RuntimeError, subprocess.SubprocessError) as e:
                info.update(status="infra", error=str(e))
        save(folder / "run.json", info)
        print(t["id"], mode, info["status"], info["seconds"], flush=True)


def main():
    from grade import review
    from report import report

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", action="append", choices=[t["id"] for t in TASKS])
    parser.add_argument("--mode", action="append", choices=MODES)
    parser.add_argument("--frontier")
    parser.add_argument("--resume", type=Path)
    args = parser.parse_args()
    if args.resume:
        root = args.resume.resolve()
        plan = json.loads((root / "manifest.json").read_text())
        if any({k: v for k, v in t.items() if k != "modes"} not in TASKS for t in plan["tasks"]):
            parser.error("Resume requires the original public task definitions")
    else:
        modes = list(dict.fromkeys(args.mode or MODES))
        if set(modes) - {"local"} and not (args.frontier or "").startswith("openai-codex/"):
            parser.error("Supply --frontier openai-codex/MODEL or select --mode local")
        tasks = [
            dict(t, modes=random.sample(modes, len(modes)))
            for t in TASKS
            if not args.task or t["id"] in args.task
        ]
        random.shuffle(tasks)
        root = HERE / "results" / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6])
        root.mkdir(parents=True, mode=0o700)
        plan = dict(tasks=tasks, frontier=args.frontier, elapsed=0)
        save(root / "manifest.json", plan)
    print(root, flush=True)
    setup(plan["tasks"])
    start = time.monotonic()

    def stop(*_):
        raise SystemExit("75 minute limit")

    signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, max(0.001, 4500 - plan["elapsed"]))

    def remaining():
        seconds = 4500 - plan["elapsed"] - (time.monotonic() - start)
        if seconds <= 0:
            raise SystemExit("75 minute limit")
        return seconds

    try:
        for t in plan["tasks"]:
            task = root / t["id"]
            for mode in t["modes"]:
                folder = task / mode
                if not (folder / "run.json").exists():
                    solve(t, mode, folder, plan["frontier"], remaining)
            review(t, task, min(90, remaining()))
    finally:
        signal.alarm(0)
        plan["elapsed"] += time.monotonic() - start
        save(root / "manifest.json", plan)
        report(root)


if __name__ == "__main__":
    main()
