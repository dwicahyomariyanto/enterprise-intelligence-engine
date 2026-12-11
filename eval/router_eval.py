"""Score the rule-based router on the golden set and on the held-out paraphrases.

Usage: python eval/router_eval.py   ->   results/phase3/router_rules.json
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from engine.router import route
from eval.score import CATEGORY_ORDER, GOLDEN

ROOT = Path(__file__).resolve().parents[1]
HELDOUT = Path(__file__).with_name("router_heldout.jsonl")
OUT = ROOT / "results" / "phase3" / "router_rules.json"


def evaluate(rows: list[dict], key: str = "category") -> dict:
    by = defaultdict(list)
    confusion = Counter()
    for r in rows:
        got = route(r["question"])
        by[r.get(key, "all")].append(got == r["expected_route"])
        confusion[(r["expected_route"], got)] += 1
    per = {k: {"n": len(v), "accuracy": sum(v) / len(v)} for k, v in by.items()}
    total = [x for v in by.values() for x in v]
    return {
        "accuracy": sum(total) / len(total),
        "n": len(total),
        "per_group": per,
        "confusion": {f"{a}->{b}": n for (a, b), n in sorted(confusion.items())},
    }


def main(write: bool = True) -> dict:
    golden = [json.loads(x) for x in GOLDEN.read_text().splitlines()]
    heldout = [json.loads(x) for x in HELDOUT.read_text().splitlines()]
    result = {
        "golden": evaluate(golden),
        "heldout": evaluate([{**h, "category": h["expected_route"]} for h in heldout]),
        "heldout_misses": [
            {"question": h["question"], "expected": h["expected_route"], "got": route(h["question"])}
            for h in heldout
            if route(h["question"]) != h["expected_route"]
        ],
    }
    if write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(result, indent=2) + "\n")
    g, h = result["golden"], result["heldout"]
    print(f"golden:  {g['accuracy']:.0%} of {g['n']}")
    for c in CATEGORY_ORDER:
        if c in g["per_group"]:
            print(f"  {c:18} {g['per_group'][c]['accuracy']:.0%}")
    print(f"held-out: {h['accuracy']:.0%} of {h['n']}")
    for m in result["heldout_misses"]:
        print(f"  miss: expected {m['expected']}, got {m['got']}: {m['question']}")
    return result


if __name__ == "__main__":
    main()
