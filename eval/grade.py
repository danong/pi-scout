"""Grade shuffled answers without showing the producing configuration."""
import argparse
import json
import random
from pathlib import Path


def judgments(root):
    path = root / "grades.jsonl"
    return {g["run_id"]: g for g in map(json.loads, path.read_text().splitlines())} if path.exists() else {}


def ask(prompt, choices):
    while (value := input(prompt).strip().lower()) not in choices:
        print("Choose from", ", ".join(choices))
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    root = parser.parse_args().experiment
    tasks = {t["id"]: t for t in json.loads((root / "manifest.json").read_text())["tasks"]}
    graded = judgments(root)
    paths = list(root.glob("*/*/run.json"))
    random.shuffle(paths)
    for path in paths:
        run = json.loads(path.read_text())
        if run["run_id"] in graded:
            continue
        task = tasks[run["task"]]
        total = len(task["checks"])
        print("\n", task["prompt"])
        for i, check in enumerate(task["checks"], 1):
            print(i, check)
        print("\n", path.with_name("answer.md").read_text() or "(no answer)")
        if run["status"] != "completed":
            print("Incomplete execution. This attempt fails regardless of score.")
        score = int(ask("Checks met? ", [str(i) for i in range(total + 1)]))
        error = ask("Material factual error (y/n)? ", ["y", "n"]) == "y"
        grade = dict(run_id=run["run_id"], score=score, total=total, error=error,
                     passed=score == total and not error and run["status"] == "completed",
                     notes=input("Notes (optional) ").strip())
        with (root / "grades.jsonl").open("a") as f:
            print(json.dumps(grade), file=f)


if __name__ == "__main__":
    main()
