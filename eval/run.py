"""Run a pipeline over the golden set and log every case.

Writes results/runs/<run_id>/predictions.jsonl (one line per case, raw model
output included) and run.json (configuration, git commit, golden-set hash),
then scores the run.

Usage:
  LLM_BASE_URL=... LLM_API_KEY=... python eval/run.py --model <model-id> --retrieval naive
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from engine.llm import ChatModel, OpenAICompatibleModel
from engine.ontology import User
from engine.pipelines import PlainRAG
from engine.retrieval import Retriever
from eval.score import GOLDEN, score_run, to_markdown

ROOT = Path(__file__).resolve().parents[1]


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run(
    model: ChatModel,
    retrieval: str,
    out_root: Path,
    k: int = 5,
    limit: int | None = None,
    categories: list[str] | None = None,
    label: str = "",
    pipeline: str = "plain_rag",
    resume: Path | None = None,
    per_category: int | None = None,
    cases_path: Path = GOLDEN,
    database: str | None = None,
    defences=None,
) -> Path:
    """Run `pipeline` over the golden set. With `resume`, re-use that run directory and
    only run the cases that are missing or ended in an error (e.g. a quota interruption)."""
    cases = [json.loads(x) for x in cases_path.read_text().splitlines()]
    if categories:
        cases = [c for c in cases if c["category"] in categories]
    if per_category:  # the first n cases of each category, for small smoke tests across the whole set
        taken: dict[str, int] = {}
        picked = []
        for c in cases:
            if taken.get(c["category"], 0) < per_category:
                taken[c["category"]] = taken.get(c["category"], 0) + 1
                picked.append(c)
        cases = picked
    cases = cases[:limit] if limit else cases
    if pipeline == "ontology_agent":
        from engine.defences import Defences
        from engine.pipelines.ontology_agent import OntologyAgent
        from engine.store import Store

        store = Store(database=database) if database else Store()
        runner = OntologyAgent(store, model, defences=Defences.from_names(defences))
    elif defences:
        raise ValueError("defences apply to the ontology_agent pipeline only")
    else:
        runner = PlainRAG(Retriever(mode=retrieval), model, k=k)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    kept: list[str] = []
    if resume:
        run_dir = resume
        meta = json.loads((run_dir / "run.json").read_text())
        same = all(meta.get(k) == runner.config.get(k) for k in ("pipeline", "prompt_version"))
        if not same or meta.get("model") != model.name:
            raise ValueError(f"cannot resume {run_dir}: different pipeline, prompt or model")
        lines = (run_dir / "predictions.jsonl").read_text().splitlines()
        kept = [x for x in lines if "error" not in json.loads(x)]
        done = {json.loads(x)["id"] for x in kept}
        cases = [c for c in cases if c["id"] not in done]
        meta.pop("aborted", None)
        meta.setdefault("resumed_at", []).append(stamp)
    else:
        safe_model = model.name.replace("/", "_").replace(":", "_")
        mode = runner.config["retrieval_mode"]
        run_dir = out_root / f"{stamp}_{runner.config['pipeline']}_{mode}_{safe_model}{label}"
        run_dir.mkdir(parents=True, exist_ok=True)
        meta = {
            **runner.config,
            "started_at": stamp,
            "git_commit": git_commit(),
            "eval_set": cases_path.name,
            "database": database,
            "golden_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
            "n_cases": len(cases),
            "python": platform.python_version(),
        }
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    consecutive_errors, max_consecutive = 0, int(os.environ.get("LLM_MAX_CONSECUTIVE_ERRORS", "5"))
    with (run_dir / "predictions.jsonl").open("w") as f:
        for line in kept:
            f.write(line + "\n")
        for i, case in enumerate(cases, start=1):
            user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
            record = {"id": case["id"], "category": case["category"]}
            try:
                record |= runner.run(case["question"], user)
            except Exception as err:  # logged, scored as run_error, never silently dropped
                record |= {"error": f"{type(err).__name__}: {err}", "retrieved": []}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            consecutive_errors = consecutive_errors + 1 if "error" in record else 0
            if consecutive_errors >= max_consecutive:  # e.g. a daily quota is exhausted: stop, do not burn hours
                meta |= {"aborted": f"{consecutive_errors} consecutive errors at case {i}/{len(cases)}"}
                (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
                print(f"aborting run: {meta['aborted']}", file=sys.stderr)
                break
            print(f"[{i}/{len(cases)}] {case['id']}", file=sys.stderr)
            time.sleep(float(os.environ.get("LLM_SLEEP_S", "0")))  # pacing for free-tier rate limits
    return run_dir


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="model ID at the endpoint in LLM_BASE_URL")
    ap.add_argument("--retrieval", choices=["naive", "filtered"], default="naive")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--categories", nargs="*")
    ap.add_argument("--label", default="")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "runs")
    args = ap.parse_args()
    run_dir = run(
        OpenAICompatibleModel.from_env(args.model),
        args.retrieval,
        args.out,
        args.k,
        args.limit,
        args.categories,
        args.label,
    )
    print(to_markdown(score_run(run_dir)))
    print(f"\nLogs: {run_dir}")


if __name__ == "__main__":
    main()
