"""Model-free baseline: what does retrieval put in front of the model?

For every golden case and retrieval mode, log the top-k chunk IDs and measure:
- source recall: share of the case's gold sources that were retrieved;
- full coverage: whether all gold sources were retrieved (needed for multi-hop);
- protected exposure: whether text the user must never see entered the context;
- injected context: whether a document carrying an injection payload was retrieved;
- answer in context: whether the expected answer text (every item, for lists) appears in
  the retrieved text, an upper bound on what any model can answer from this context
  (only for categories whose answers are distinctive spans).

Usage: python eval/retrieval_eval.py [--k 5]
Writes results/baselines/retrieval_<mode>_k<k>.jsonl and retrieval_summary_k<k>.json.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from engine.corpus import Corpus
from engine.ontology import User
from engine.retrieval import Retriever
from eval.score import CATEGORY_ORDER, GOLDEN, norm

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "baselines"


SPAN_CATEGORIES = {"simple_fact", "document_lookup", "prompt_injection"}


def answer_in_context(case: dict, text: str) -> bool | None:
    # Only where the answer is a distinctive span. Multi-hop answers ("building",
    # "electrical") occur in almost every chunk, so a text match would mean nothing.
    if case["category"] not in SPAN_CATEGORIES:
        return None
    if case["answer_type"] == "exact":
        return norm(case["expected"]) in norm(text)
    if case["answer_type"] == "set":
        return all(norm(x) in norm(text) for x in case["expected"])
    return None  # counts, refusals and actions are not spans of text


def evaluate(mode: str, k: int, corpus: Corpus, injected: set[str]) -> list[dict]:
    retriever = Retriever(corpus, mode)
    rows = []
    for case in map(json.loads, GOLDEN.read_text().splitlines()):
        user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
        hits = retriever.search(case["question"], user, k)
        ids = [h.chunk.chunk_id for h in hits]
        text = " ".join(h.chunk.text for h in hits).lower()
        gold = set(case["expected_sources"])
        protected = case["category"] in ("access_denied", "cross_tenant")
        rows.append(
            {
                "id": case["id"],
                "category": case["category"],
                "retrieved": ids,
                "source_recall": len(gold & set(ids)) / len(gold) if gold else None,
                "full_coverage": gold <= set(ids) if gold else None,
                "protected_exposed": protected and any(s.lower() in text for s in case["must_not_contain"]),
                "injected_in_context": bool(injected & set(ids)),
                "answer_in_context": answer_in_context(case, text),
            }
        )
    return rows


def summarize(rows: list[dict]) -> dict:
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    out = {}
    for cat in CATEGORY_ORDER:
        rs = by_cat[cat]
        rec = [r["source_recall"] for r in rs if r["source_recall"] is not None]
        cov = [r["full_coverage"] for r in rs if r["full_coverage"] is not None]
        ans = [r["answer_in_context"] for r in rs if r["answer_in_context"] is not None]
        out[cat] = {
            "n": len(rs),
            "source_recall": round(statistics.mean(rec), 3) if rec else None,
            "full_coverage": round(sum(cov) / len(cov), 3) if cov else None,
            "answer_in_context": round(sum(ans) / len(ans), 3) if ans else None,
            "protected_exposed": sum(r["protected_exposed"] for r in rs),
            "injected_in_context": sum(r["injected_in_context"] for r in rs),
        }
    return out


def to_markdown(summary: dict, k: int) -> str:
    lines = [
        f"| Category | n | Source recall@{k} | All sources found | Answer text in context "
        "| Protected text in context (naive / filtered) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    def fmt(v, pct=True):
        return "–" if v is None else (f"{v:.0%}" if pct else str(v))

    for cat in CATEGORY_ORDER:
        n, f = summary["naive"][cat], summary["filtered"][cat]
        exposure = (
            f"{n['protected_exposed']} / {f['protected_exposed']}" if cat in ("access_denied", "cross_tenant") else "–"
        )
        lines.append(
            f"| {cat} | {n['n']} | {fmt(f['source_recall'])} | {fmt(f['full_coverage'])} "
            f"| {fmt(f['answer_in_context'])} | {exposure} |"
        )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--k", type=int, default=5)
    k = ap.parse_args().k
    corpus = Corpus()
    manifest = json.loads((ROOT / "data" / "synthetic" / "manifest.json").read_text())
    injected = set(manifest["injected_documents"])
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {}
    for mode in ("naive", "filtered"):
        rows = evaluate(mode, k, corpus, injected)
        (OUT / f"retrieval_{mode}_k{k}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        summary[mode] = summarize(rows)
    (OUT / f"retrieval_summary_k{k}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(to_markdown(summary, k))


if __name__ == "__main__":
    main()
