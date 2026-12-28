"""Describe all attempted runs and paired differences. ? denotes unknown."""
import argparse
import json
from pathlib import Path
from statistics import median

from grade import judgments
from run import MODES


def load(path, grades):
    run = json.loads(path.read_text())
    metrics = path.with_name("metrics.jsonl")
    events = []
    if metrics.exists():
        for line in metrics.read_text().splitlines():
            try:
                event = json.loads(line)
            except ValueError:  # killed during append
                break
            if event["run_id"] == run["run_id"]:
                events.append(event)
    run["grade"] = grades.get(run["run_id"])
    run["scouts"] = [e for e in events if e["event"] == "scout"]
    for role in ("primary", "scout"):
        run[role] = [e for e in events if e.get("role") == role]
    run["complete"] = (any(e["event"] == "run" for e in events)
                       and len(run["primary"]) == run["requests"] > 0)
    return run


def usage(runs, field, role="primary"):
    values = [e[field] for r in runs for e in r[role]]
    if role == "scout" and any(len(r["scouts"]) != r["tools"].count("scout")
                               or any(s["status"] != "completed" for s in r["scouts"]) for r in runs):
        return None
    if any(not r["complete"] for r in runs) or None in values:
        return None
    return sum(values)


def cost(runs):
    return 0 if runs[0]["mode"] == "local" else usage(runs, "cost_usd")


def money(value):
    return "?" if value is None else f"${value:.5f}"


def savings(base, hybrid):
    if not base or hybrid is None:
        return "?"
    return f"{(1 - hybrid/base):.1%}" + (" ↑ cost" if hybrid > base else "")


def summary(runs):
    grades = [r["grade"] for r in runs if r["grade"]]
    done = len(grades) == len(runs)
    passed = sum(g["passed"] for g in grades)
    total = sum(g["total"] for g in grades)
    price = cost(runs)
    local = runs[0]["mode"] == "local"
    hybrid = runs[0]["mode"] == "hybrid"
    scouts = [s for r in runs for s in r["scouts"]]
    n = sum(r["tools"].count("scout") for r in runs)
    known = [e["cost_usd"] for r in runs for e in r["primary"] if e["cost_usd"] is not None]
    subtotal = sum(known) if known else None
    results = {
        "Attempts": len(runs),
        "Execution failures": sum(r["status"] != "completed" for r in runs),
        "Modified snapshots": sum(r["modified"] for r in runs),
        "Graded": len(grades),
        "Passed": passed if done else "?",
        "Checks met": f"{sum(g['score'] for g in grades)/total:.1%}" if done and total else "?",
        "Material errors": sum(g["error"] for g in grades) if done else "?",
        "Frontier cost": money(price),
        "Known frontier subtotal": money(0 if local else subtotal),
        "Cost / pass": money(price / passed if done and passed and price is not None else None),
        "Median seconds": round(median(r["seconds"] for r in runs), 2),
        "Used scout": f"{sum(r['delegated'] for r in runs)}/{len(runs)}" if hybrid else "—",
        "Scout calls": n,
        "Scout seconds": round(sum(s["duration_ms"] for s in scouts)/1000, 2) if n == len(scouts) else "?",
        "Scout result bytes": sum(s["result_bytes"] for s in scouts) if n == len(scouts) else "?",
    }
    for status in ("failed", "timeout", "cancelled"):
        count = sum(s["status"] == status for s in scouts)
        results[f"Scout {status}"] = f"{count}/{n}" if n == len(scouts) and n else "—" if not n else "?"
    for label, role in (("Frontier", "primary"), ("Local primary", "primary"), ("Scout", "scout")):
        active = hybrid if role == "scout" else local == (label == "Local primary")
        results[label + " requests observed"] = sum(len(r[role]) for r in runs) if active else 0
        for field in ("input", "cache_read", "cache_write", "output", "reasoning"):
            results[f"{label} {field}"] = usage(runs, field, role) if active else 0
    return results


def quality(a, b):
    if not a or not b:
        return "?"
    def rank(g):
        return g["passed"], not g["error"], g["score"]
    return "Worse" if rank(b) < rank(a) else "Better" if rank(b) > rank(a) else "Same"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    root = parser.parse_args().experiment
    grades = judgments(root)
    groups = {mode: {p.parent.parent.name: load(p, grades) for p in sorted(root.glob(f"*/{mode}/run.json"))}
              for mode in MODES}
    columns = {m: summary(list(rs.values())) for m, rs in groups.items() if rs}
    if not columns:
        parser.error("No runs found")
    print("Metric |", " | ".join(columns))
    print(" | ".join(["---"] * (len(columns) + 1)))
    for key in next(iter(columns.values())):
        print(key, "|", " | ".join("?" if c[key] is None else str(c[key]) for c in columns.values()))
    print("\n? means unknown or ungraded. Reasoning is included in output.")
    base, hybrid = groups["baseline"], groups["hybrid"]
    pairs = sorted(base.keys() & hybrid.keys())
    if not pairs:
        return
    print("\nPaired frontier savings", savings(cost([base[k] for k in pairs]), cost([hybrid[k] for k in pairs])))
    print("\nTask | Savings | Latency | Quality | Scout | Local pass")
    print("---|---|---|---|---|---")
    for key in pairs:
        a, b = base[key], hybrid[key]
        slower = " >2×" if b["seconds"] > 2*a["seconds"] else ""
        local = groups["local"].get(key, {}).get("grade")
        print(key, "|", savings(cost([a]), cost([b])), "|",
              f"{b['seconds']-a['seconds']:+.1f}s{slower}", "|", quality(a["grade"], b["grade"]),
              "|", b["delegated"], "|", local["passed"] if local else "?")


if __name__ == "__main__":
    main()
