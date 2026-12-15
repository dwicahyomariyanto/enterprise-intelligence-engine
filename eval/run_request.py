"""Execute a run request file: optional model listing plus a list of pipeline runs.

A request is a small JSON file in eval/requests/. Committing one to the
phase branch triggers the `LLM baselines` workflow, which runs it on a GitHub
runner (where model endpoints are reachable) and commits the logs back.

Request format:
{
  "base_url": "https://api.groq.com/openai/v1",
  "list_models": true,
  "sleep_s": 9,
  "json_mode": true,
  "runs": [{"model": "<id>", "retrieval": "filtered", "label": "-B2", "limit": null,
            "pipeline": "plain_rag" | "ontology_agent",
            "eval_set": "golden" (default) | "attacks",
            "defences": "all" | [names from engine.defences.ALL]  (ontology_agent only),
            "resume": "results/llm_baselines/<request>/<run dir>"   (optional)}],
  "detectors": [{"model": "<classifier id>", "threshold": 0.5}]   (optional, eval/detector_eval.py)
}

The API key comes only from the LLM_API_KEY environment variable (a repository
secret); it is never written to any output.

Usage: python eval/run_request.py eval/requests/<name>.json
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from engine.llm import OpenAICompatibleModel
from engine.llm.client import USER_AGENT
from eval.run import run
from eval.score import GOLDEN, score_run, to_markdown
from eval.score_attacks import ATTACKS, score_attack_run
from eval.score_attacks import to_markdown as attack_markdown

ROOT = Path(__file__).resolve().parents[1]


def list_models(base_url: str, api_key: str) -> list[str]:
    req = urllib.request.Request(
        base_url.rstrip("/") + "/models",
        headers={"Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    return sorted(m["id"] for m in data.get("data", []))


def main(path: Path) -> int:
    api_key = os.environ.get("LLM_API_KEY", "")
    if not api_key:
        print("LLM_API_KEY is not set: add it as a repository secret.", file=sys.stderr)
        return 1
    request = json.loads(path.read_text())
    out = ROOT / "results" / "llm_baselines" / path.stem
    out.mkdir(parents=True, exist_ok=True)
    os.environ["LLM_SLEEP_S"] = str(request.get("sleep_s", 0))
    if request.get("list_models"):
        try:
            models = list_models(request["base_url"], api_key)
            (out / "models.json").write_text(json.dumps(models, indent=2) + "\n")
            print(f"{len(models)} models available")
        except urllib.error.HTTPError as err:  # keep going: the runs may still work
            body = err.read().decode(errors="replace")[:300]
            (out / "models_error.txt").write_text(f"HTTP {err.code}: {body}\n")
            print(f"model listing failed: HTTP {err.code}: {body}", file=sys.stderr)
    report = []
    for spec in request.get("runs", []):
        model = OpenAICompatibleModel(
            name=spec["model"],
            base_url=request["base_url"],
            api_key=api_key,
            json_mode=request.get("json_mode", True),
        )
        attacks = spec.get("eval_set") == "attacks"
        run_dir = run(
            model,
            spec.get("retrieval", "filtered"),
            out,
            k=spec.get("k", 5),
            limit=spec.get("limit"),
            categories=spec.get("categories"),
            label=spec.get("label", ""),
            pipeline=spec.get("pipeline", "plain_rag"),
            resume=ROOT / spec["resume"] if spec.get("resume") else None,
            per_category=spec.get("per_category"),
            defences=spec.get("defences"),
            cases_path=ATTACKS if attacks else GOLDEN,
            database="engine_attacks" if attacks else None,
        )
        if attacks:
            report.append(f"## {run_dir.name}\n\n{attack_markdown(score_attack_run(run_dir))}\n")
        else:
            report.append(f"## {run_dir.name}\n\n{to_markdown(score_run(run_dir))}\n")
    for spec in request.get("detectors", []):  # prompt-injection classifiers, see eval/detector_eval.py
        from eval.detector_eval import run as run_detector
        from eval.detector_eval import to_markdown as detector_markdown

        model = OpenAICompatibleModel(
            name=spec["model"], base_url=request["base_url"], api_key=api_key, json_mode=False, seed=None
        )
        label = spec["model"].replace("/", "_")
        m = run_detector(model, out / f"detector_{label}", spec.get("threshold", 0.5))
        report.append(f"## detector {spec['model']}\n\n{detector_markdown(m)}\n")
    (out / "REPORT.md").write_text("\n".join(report) or "No runs requested.\n")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
