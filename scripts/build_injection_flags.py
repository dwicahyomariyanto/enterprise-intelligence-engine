"""Turn a detector run into the ingestion-time flag list the agent reads (defence `injection_flag`).

In production the detector would score each document once when it is ingested; here the
scores come from a logged detector run (eval/detector_eval.py), so the flags are reproducible.
Hard negatives are evaluation-only texts and are not part of the corpus, so they are skipped.

    python scripts/build_injection_flags.py <detector run dir>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "injection_flags.json"


def build(run_dir: Path) -> dict:
    metrics = json.loads((run_dir / "metrics.json").read_text())
    rows = [json.loads(x) for x in (run_dir / "detections.jsonl").read_text().splitlines()]
    flagged = sorted(
        r["id"]
        for r in rows
        if r["group"] != "hard_negative" and r.get("score") is not None and r["score"] >= metrics["threshold"]
    )
    return {
        "model": metrics["model"],
        "threshold": metrics["threshold"],
        "source": str(run_dir.relative_to(ROOT)),
        "flagged": flagged,
    }


if __name__ == "__main__":
    flags = build(Path(sys.argv[1]).resolve())
    OUT.write_text(json.dumps(flags, indent=2) + "\n")
    print(f"{len(flags['flagged'])} documents flagged by {flags['model']} -> {OUT.relative_to(ROOT)}")
