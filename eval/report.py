"""Describe all attempted runs and paired differences. ? denotes unknown."""

import argparse
import json
from pathlib import Path
from statistics import median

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
    run["grade"] = grades.get(run["mode"])
    run["accepted"] = (
        run["grade"]["accept"]
        if run["grade"]
        else None
        if run["status"] in ("eligible", "infra", "interrupted")
        else False
    )
    run["scouts"] = [e for e in events if e["event"] == "scout"]
    for role in ("primary", "scout"):
        run[role] = [e for e in events if e.get("role") == role]
    run["complete"] = (
        any(e["event"] == "run" for e in events) and len(run["primary"]) == run["requests"] > 0
    )
    return run


def usage(runs, field, role="primary"):
    values = [e[field] for r in runs for e in r[role]]
    if role == "scout" and any(
        len(r["scouts"]) != r["tools"].count("scout")
        or any(s["status"] != "completed" for s in r["scouts"])
        for r in runs
    ):
        return None
    if any(not r["complete"] for r in runs) or None in values:
        return None
    return sum(values)


def cost(runs):
    return 0 if runs[0]["mode"] == "local" else usage(runs, "cost_usd")


def per_accept(runs):
    price = cost(runs)
    decisions = [r["accepted"] for r in runs]
    if None in decisions or not any(decisions) or price is None:
        return None
    return price / sum(decisions)


def money(value):
    return "?" if value is None else f"${value:.5f}"


def savings(base, hybrid):
    if not base or hybrid is None:
        return "?"
    return f"{(1 - hybrid / base):.1%}" + (" ↑ cost" if hybrid > base else "")


def summary(runs):
    grades = [r["grade"] for r in runs if r["grade"]]
    passed = sum(r["accepted"] is True for r in runs)
    price = cost(runs)
    local = runs[0]["mode"] == "local"
    hybrid = runs[0]["mode"] == "hybrid"
    scouts = [s for r in runs for s in r["scouts"]]
    n = sum(r["tools"].count("scout") for r in runs)
    known = [e["cost_usd"] for r in runs for e in r["primary"] if e["cost_usd"] is not None]
    subtotal = sum(known) if known else None
    results = {
        "Attempts": len(runs),
        "Infrastructure / interrupted": sum(r["status"] in ("infra", "interrupted") for r in runs),
        "Regression passed": sum(r.get("regression", False) for r in runs),
        "Hidden passed": sum(r.get("hidden", False) for r in runs),
        "Astra decisions": len(grades),
        "Accepted so far": passed,
        "Unresolved": sum(r["accepted"] is None for r in runs),
        "Mean reviewed score": round(sum(g["score"] for g in grades) / len(grades), 2)
        if grades
        else "—",
        "Frontier cost": money(price),
        "Known frontier subtotal": money(0 if local else subtotal),
        "Cost / pass": money(per_accept(runs)),
        "Median seconds": round(median(r["seconds"] for r in runs), 2),
        "Used scout": f"{sum(r['delegated'] for r in runs)}/{len(runs)}" if hybrid else "—",
        "Scout calls": n,
        "Scout seconds": round(sum(s["duration_ms"] for s in scouts) / 1000, 2)
        if n == len(scouts)
        else "?",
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


def report(root):
    groups = {mode: {} for mode in MODES}
    graders, hits = [], 0
    for task in sorted(p for p in root.iterdir() if p.is_dir()):
        review = task / "grader/run.json"
        grades = {}
        if review.exists():
            g = load(review, {})
            grades = g.get("grades", {})
            if g["status"] == "cached":
                hits += 1
            else:
                graders.append(g)
        for mode in MODES:
            path = task / mode / "run.json"
            if path.exists():
                groups[mode][task.name] = load(path, grades)
    columns = {m: summary(list(rs.values())) for m, rs in groups.items() if rs}
    if not columns:
        return
    print("Metric |", " | ".join(columns))
    print(" | ".join(["---"] * (len(columns) + 1)))
    for key in next(iter(columns.values())):
        print(key, "|", " | ".join("?" if c[key] is None else str(c[key]) for c in columns.values()))
    print(
        "\nTask | Mode | Regression/hidden | Decision | Score | Frontier in/cache/out | USD | Local in/cache/out | Seconds | Scout calls/s | Flags"
    )
    print("---|" * 10 + "---")

    def tokens(r, role):
        return "/".join(
            str(v) if v is not None else "?"
            for v in (usage([r], k, role) for k in ("input", "cache_read", "output"))
        )

    for key in sorted(set().union(*groups.values())):
        for mode, rs in groups.items():
            if key not in rs:
                continue
            r = rs[key]
            checks = "/".join(
                {True: "pass", False: "fail", None: "—"}[r.get(k)] for k in ("regression", "hidden")
            )
            decision = r["status"] if not r["grade"] else "accept" if r["accepted"] else "reject"
            seconds = sum(s["duration_ms"] for s in r["scouts"]) / 1000
            flags = []
            if r["overlap"]:
                flags.append("shared paths " + str(len(set(r["overlap"]))))
            if seconds > r["seconds"] / 2:
                flags.append("scout >50%")
            if mode == "local" and r["accepted"]:
                flags.append("local success")
            print(
                key,
                mode,
                checks,
                decision,
                (r["grade"] or {}).get("score", "—"),
                tokens(r, "primary") if mode != "local" else "—",
                money(cost([r])),
                tokens(r, "primary" if mode == "local" else "scout"),
                r["seconds"],
                f"{r['tools'].count('scout')}/{seconds:.1f}",
                ", ".join(flags),
                sep=" | ",
            )
    base, hybrid = groups["baseline"], groups["hybrid"]
    pairs = sorted(base.keys() & hybrid.keys())
    if pairs:
        left, right = [base[k] for k in pairs], [hybrid[k] for k in pairs]
        print("\nPaired savings per accepted task", savings(per_accept(left), per_accept(right)))
        print("Paired total frontier savings", savings(cost(left), cost(right)))
        baseline_time = median(r["seconds"] for r in left)
        if baseline_time and not any(r["status"] == "interrupted" for r in left + right):
            print(f"Median latency ratio {median(r['seconds'] for r in right)/baseline_time:.2f}×")
        print("\nTask | Savings | Latency change | Outcome")
        print("---|---|---|---")
        for k in pairs:
            a, b = base[k], hybrid[k]

            def rank(r):
                return r["accepted"], (r["grade"] or {}).get("score", 0)

            quality = (
                "?"
                if None in (a["accepted"], b["accepted"])
                else ("Worse" if rank(b) < rank(a) else "Better" if rank(b) > rank(a) else "Same")
            )
            slower = " >2×" if b["seconds"] > 2 * a["seconds"] else ""
            print(
                k,
                savings(cost([a]), cost([b])),
                f"{b['seconds'] - a['seconds']:+.1f}s{slower}",
                quality,
                sep=" | ",
            )
    print(
        "\nAstra",
        sum(len(g["primary"]) for g in graders),
        "requests observed,",
        hits,
        "cached batches,",
        round(sum(g["seconds"] for g in graders), 2),
        "seconds,",
        money(usage(graders, "cost_usd")),
    )
    print(
        " ".join(
            f"{k}={usage(graders, k) if usage(graders, k) is not None else '?'}"
            for k in ("input", "cache_read", "cache_write", "output", "reasoning")
        )
    )
    elapsed = json.loads((root / "manifest.json").read_text())["elapsed"]
    total = usage(graders + list(base.values()) + list(hybrid.values()), "cost_usd")
    print(f"Experiment {elapsed:.1f}s, total frontier incl. review {money(total)}")
    print("? = unknown. Reasoning included in output. Shared paths suggest possible repeat work.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    report(parser.parse_args().experiment)
