"""Run fresh Pi processes against one pinned Git tree per task."""
import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODES = ["baseline", "hybrid", "local"]


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def snapshot(repo, commit, cwd):
    if not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", commit):
        raise ValueError("Use a full Git commit hash")
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "-C", Path(repo).expanduser(), "archive", commit],
                       stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tree:
            tree.extractall(cwd, filter="data")


def fingerprint(cwd):
    digest = hashlib.sha256()
    for path in sorted(cwd.rglob("*")):
        digest.update(str(path.relative_to(cwd)).encode())
        digest.update(str(path.lstat().st_mode).encode())
        if path.is_symlink():
            digest.update(os.readlink(path).encode())
        elif path.is_file():
            with path.open("rb") as file:
                digest.update(hashlib.file_digest(file, "sha256").digest())
    return digest.hexdigest()


def parse(stream):
    last = {}
    tools = []
    requests = 0
    for line in stream:
        if not line.endswith(b"\n"):  # interrupted JSON event
            break
        event = json.loads(line)
        if event["type"] == "tool_execution_start":
            tools.append(event["toolName"])
        if event["type"] == "message_end" and event["message"]["role"] == "assistant":
            last = event["message"]
            requests += 1
    return last, tools, requests


def attempt(task, mode, folder, args, order):
    folder.mkdir(parents=True)
    run_id = uuid.uuid4().hex
    model = args.local if mode == "local" else args.frontier
    thinking = "off" if mode == "local" else args.thinking
    tools = "read,grep,find,ls" + (",scout" if mode == "hybrid" else "")
    command = ["pi", "-ne", "-ns", "-np", "--no-mcp", "-e", str(ROOT / "src/index.ts"),
               "--tools", tools, "--model", model, "--thinking", thinking,
               "--mode", "json", "--no-session", "-p", task["prompt"]]
    env = dict(os.environ, PI_SCOUT_DIR=str(folder), PI_SCOUT_RUN_ID=run_id,
               PI_SCOUT_MODEL=args.local, PI_SCOUT_BASELINE=str(int(mode != "hybrid")))
    info = dict(order=order, run_id=run_id, mode=mode, model=model, thinking=thinking, timeout=args.timeout,
                status="failed", task=task["id"], tools=[], requests=0)
    answer = ""
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        snapshot(task["repo"], task["commit"], cwd)
        before = fingerprint(cwd)
        start = time.monotonic()
        with (folder / "stderr.log").open("wb") as err, tempfile.TemporaryFile() as stream:
            try:
                proc = subprocess.run(command, cwd=cwd, env=env, stdout=stream,
                                      stderr=err, stdin=subprocess.DEVNULL, timeout=args.timeout)
                info["exit"] = proc.returncode
            except subprocess.TimeoutExpired:
                info["status"] = "timeout"
            stream.seek(0)
            info["seconds"] = round(time.monotonic() - start, 3)
            info["modified"] = before != fingerprint(cwd)
            try:
                last, info["tools"], info["requests"] = parse(stream)
                info["stop"] = last.get("stopReason")
                info["error"] = last.get("errorMessage")
                answer = "\n".join(c["text"] for c in last.get("content", []) if c["type"] == "text")
                if (info.get("exit") == 0 and info["stop"] == "stop" and answer.strip()
                        and not info["modified"] and model == f"{last['provider']}/{last['model']}"):
                    info["status"] = "completed"
            except (ValueError, KeyError, TypeError) as exc:
                info["error"] = f"Malformed Pi JSON: {exc}"
    info["delegated"] = "scout" in info["tools"]
    save(folder / "run.json", info)
    (folder / "answer.md").write_text(answer)
    print(task["id"], mode, info["status"], info["seconds"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "eval/tasks.example.json")
    parser.add_argument("--task", action="append")
    parser.add_argument("--mode", action="append", choices=MODES)
    parser.add_argument("--frontier")
    parser.add_argument("--local", default=os.getenv("PI_SCOUT_MODEL", "basalt/qwen4"))
    parser.add_argument("--thinking", default="medium")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    modes = args.mode or MODES
    if args.timeout <= 0:
        parser.error("Timeout must be positive")
    if set(modes) - {"local"} and (not args.frontier or args.frontier == args.local):
        parser.error("Supply a distinct --frontier provider/model or select --mode local")
    data = json.loads(args.manifest.read_text())
    tasks = {t["id"]: t for t in data["tasks"]}
    if len(tasks) != len(data["tasks"]) or any(not re.fullmatch(r"[\w-]+", k) for k in tasks):
        parser.error("Task IDs must be unique simple names")
    if args.task and set(args.task) - tasks.keys():
        parser.error("Unknown task ID")
    out = ROOT / "eval/results" / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6])
    out.mkdir(parents=True, mode=0o700)
    print(out, flush=True)
    data["pi_version"] = subprocess.check_output(["pi", "--version"], text=True).strip()
    save(out / "manifest.json", data)
    for key in dict.fromkeys(args.task or tasks):
        order = list(dict.fromkeys(modes))
        random.shuffle(order)
        for i, mode in enumerate(order):
            task = {**tasks[key]}
            for field in ("repo", "commit"):
                task.setdefault(field, data.get(field))
            attempt(task, mode, out / key / mode, args, i + 1)


if __name__ == "__main__":
    main()
