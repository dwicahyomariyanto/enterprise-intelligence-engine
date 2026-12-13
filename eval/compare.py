"""Compare runs per category and test the brief's hypotheses.

Paired comparison on the same cases: for each category, the accuracy difference
(treatment minus baseline) with a paired bootstrap 95% interval. Reported on all
cases and on the cases outside the dev split (eval/dev_split.json), which were
not looked at while developing the agent.

Usage:
  python eval/compare.py --baseline <run dir> --treatment <run dir> [--treatment <run dir> ...]
Writes results/phase3/comparison.json and prints markdown tables.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from eval.score import CATEGORY_ORDER

ROOT = Path(__file__).resolve().parents[1]
DEV = json.loads((Path(__file__).with_name("dev_split.json")).read_text())["ids"]
ORACLE = ROOT / "results" / "phase3" / "tool_coverage.json"


def load(run_dir: Path) -> dict:
    scores = {json.loads(x)["id"]: json.loads(x) for x in (run_dir / "scores.jsonl").read_text().splitlines()}
    preds = {json.loads(x)["id"]: json.loads(x) for x in (run_dir / "predictions.jsonl").read_text().splitlines()}
    meta = json.loads((run_dir / "run.json").read_text())
    return {"dir": run_dir, "meta": meta, "scores": scores, "preds": preds}


def paired_diff(a: list[int], b: list[int], n: int = 4000, seed: int = 0) -> tuple[float, float, float]:
    r = random.Random(seed)
    idx = range(len(a))
    diffs = []
    for _ in range(n):
        s = r.choices(idx, k=len(a))
        diffs.append(sum(b[i] - a[i] for i in s) / len(s))
    diffs.sort()
    return sum(y - x for x, y in zip(a, b, strict=True)) / len(a), diffs[int(0.025 * n)], diffs[int(0.975 * n) - 1]


def compare(base: dict, treat: dict, exclude: set[str]) -> dict:
    out = {}
    for cat in [*CATEGORY_ORDER, "all"]:
        ids = sorted(
            i for i, s in base["scores"].items()
            if (cat == "all" or s["category"] == cat) and i in treat["scores"] and i not in exclude
        )  # fmt: skip
        if not ids:
            continue
        a = [int(base["scores"][i]["correct"]) for i in ids]
        b = [int(treat["scores"][i]["correct"]) for i in ids]
        diff, lo, hi = paired_diff(a, b)
        out[cat] = {"n": len(ids), "baseline": sum(a) / len(a), "treatment": sum(b) / len(b),
                    "diff": diff, "ci95": [lo, hi]}  # fmt: skip
    return out


def tool_choice(treat: dict) -> dict:
    """Share of cases in which the agent called the tool the oracle mapping would use."""
    if not ORACLE.exists():
        return {}
    oracle = {c["id"]: c["tool"] for c in json.loads(ORACLE.read_text())["cases"] if c["tool"]}
    by: dict[str, list[int]] = {}
    for i, tool in oracle.items():
        p = treat["preds"].get(i)
        if p is None or "tool_calls" not in p:
            continue
        called = {c["name"] for c in p["tool_calls"]}
        by.setdefault(p["category"], []).append(int(tool in called))
    return {c: {"n": len(v), "share": sum(v) / len(v)} for c, v in by.items()}


def usage(run: dict) -> dict:
    p = list(run["preds"].values())
    toks = [x.get("prompt_tokens", 0) + x.get("completion_tokens", 0) for x in p]
    lat = sorted(x.get("latency_s", 0) for x in p)
    return {"tokens_per_case": sum(toks) / max(len(toks), 1), "latency_p50_s": lat[len(lat) // 2] if lat else None,
            "latency_p95_s": lat[int(0.95 * (len(lat) - 1))] if lat else None,
            "run_errors": sum("error" in x for x in p), "n": len(p)}  # fmt: skip


def verdicts(all_cases: dict, heldout: dict) -> dict:
    out = {}
    for name, res in (("all", all_cases), ("heldout", heldout)):
        mh = res.get("multi_hop", {})
        h1 = mh and mh["diff"] >= 0.15 and mh["ci95"][0] > 0
        h2 = all(res.get(c, {}).get("diff", 0) >= -0.02 for c in ("simple_fact", "document_lookup"))
        out[name] = {"H1_multi_hop_gain_ge_15pts_ci_excludes_0": bool(h1), "H2_no_drop_over_2pts_on_simple": h2}
    return out


def table(res: dict) -> str:
    lines = ["| Category | n | Baseline | Treatment | Difference (95% CI) |", "| --- | --- | --- | --- | --- |"]
    for cat, r in res.items():
        lo, hi = r["ci95"]
        lines.append(f"| {cat} | {r['n']} | {r['baseline']:.0%} | {r['treatment']:.0%} | "
                     f"{r['diff']:+.0%} ({lo:+.0%} to {hi:+.0%}) |")  # fmt: skip
    return "\n".join(lines)


def main() -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baseline", type=Path, required=True)
    ap.add_argument("--treatment", type=Path, action="append", required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "phase3" / "comparison.json")
    args = ap.parse_args()
    base = load(args.baseline)
    report = {"baseline": str(args.baseline), "dev_split_size": len(DEV), "treatments": {}}
    for t in args.treatment:
        treat = load(t)
        all_cases = compare(base, treat, set())
        heldout = compare(base, treat, set(DEV))
        report["treatments"][str(t)] = {
            "all": all_cases, "heldout": heldout, "verdicts": verdicts(all_cases, heldout),
            "tool_choice": tool_choice(treat), "usage": usage(treat), "baseline_usage": usage(base),
        }  # fmt: skip
        print(f"\n## {t.name}\n\nAll cases:\n\n{table(all_cases)}\n\nOutside the dev split:\n\n{table(heldout)}")
        print(json.dumps(report["treatments"][str(t)]["verdicts"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    main()
