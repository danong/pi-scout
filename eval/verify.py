"""Materialize pinned trees and run upstream checks in offline namespaces."""

import json
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
TASKS = json.loads((HERE / "tasks.json").read_text())


def repo(t):
    return CACHE / t["repo"].split("/")[-1]


def setup(tasks):
    tools = CACHE / "bin"
    tools.mkdir(parents=True, exist_ok=True)
    shutil.copy(Path.home() / ".pi/agent/bin/fd", tools)
    (tools / "python").unlink(missing_ok=True)
    (tools / "python").symlink_to("/usr/bin/python3")
    cli = tools / "dotenv"
    cli.write_text("#!/usr/bin/python3\nfrom dotenv.cli import cli\ncli()\n")
    cli.chmod(0o755)
    if not (CACHE / "deps/freezegun").exists():
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--target",
                CACHE / "deps",
                "freezegun==1.5.5",
                "python-dateutil==4.0.0",
            ],
            check=True,
        )
    for t in tasks:
        if not repo(t).exists():
            subprocess.run(
                ["git", "clone", "--bare", "https://github.com/" + t["repo"] + ".git", repo(t)],
                check=True,
            )
    probe = subprocess.check_output(
        ["bash", HERE / "box.sh", "--ro-bind", tools, "--pi", "createBashToolDefinition"],
        input=b'{"command":"test ! -e /work/.git && test ! -e /root && pwd"}',
        env={"PATH": "/usr/bin"},
        timeout=10,
    )
    if (
        json.loads(probe).get("result", {}).get("structuredContent", {}).get("output", "").strip()
        != "/work"
    ):
        raise RuntimeError("Isolated Pi shell unavailable")


def snapshot(t, cwd, revision="base"):
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "-C", repo(t), "archive", t[revision]], stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tree:
            tree.extractall(cwd, filter="data")
    if (cwd / "src/humanize").exists():
        (cwd / "src/humanize/_version.py").write_text('__version__ = "0.dev0"\n')


def verify(t, cwd, log, timeout=30):
    deadline = time.monotonic() + timeout
    results = {}
    for stage in ("regression", "hidden"):
        if stage == "hidden":
            for name in t["tests"]:
                (cwd / name).write_bytes(
                    subprocess.check_output(["git", "-C", repo(t), "show", t["reference"] + ":" + name])
                )
        with (log / f"{stage}.log").open("wb") as out:
            proc = subprocess.run(
                [
                    "bash",
                    HERE / "box.sh",
                    "--ro-bind",
                    cwd,
                    "bash",
                    "-eo",
                    "pipefail",
                    "-c",
                    t["command"],
                ],
                stdin=subprocess.DEVNULL,
                env={"PATH": "/usr/bin"},
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=deadline - time.monotonic(),
            )
        if proc.returncode in (126, 127) or (log / f"{stage}.log").read_bytes().startswith(b"bwrap:"):
            raise RuntimeError(f"{stage} infrastructure failure")
        results[stage] = proc.returncode == 0
    return results


if __name__ == "__main__":
    setup(TASKS)
    for t in TASKS:
        for revision in ("base", "reference"):
            log = CACHE / t["id"] / revision
            log.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory() as tmp:
                cwd = Path(tmp)
                snapshot(t, cwd)
                if revision == "reference":
                    names = subprocess.check_output(
                        [
                            "git",
                            "-C",
                            repo(t),
                            "diff",
                            "--name-only",
                            t["base"],
                            t["reference"],
                            "--",
                            *t["files"],
                        ],
                        text=True,
                    )
                    for name in names.splitlines():
                        (cwd / name).write_bytes(
                            subprocess.check_output(
                                ["git", "-C", repo(t), "show", t["reference"] + ":" + name]
                            )
                        )
                start = time.monotonic()
                result = verify(t, cwd, log)
                print(t["id"], revision, result, round(time.monotonic() - start, 2), flush=True)
                expected = revision == "reference"
                if (
                    not result["regression"]
                    or result["hidden"] != expected
                    or (not expected and t["failure"] not in (log / "hidden.log").read_text())
                ):
                    raise SystemExit(f"Unexpected result; inspect {log}")
