# Enterprise Intelligence Engine

A model-agnostic, ontology-grounded AI intelligence engine for architecture, engineering, construction (AEC) and permitting workflows. One versioned API serves an internal chat UI, a multi-tenant SaaS product and scheduled automations.

> **Status: Phase 4b measured.** Against 30 prompt-injection attacks, row-level security and the action gate held in every run (0 leaks, 0 injected proposals stored). The model alone was fooled in 23% of cases; five defences around it (intent-gated actions, spotlighted documents, an output link filter, a scope note, and documents flagged at ingestion by a prompt-injection classifier) bring that to **0 of 30**, while answering more of the real questions (87% → 93%). On the 155-case golden set they first cost 3.2 points (one tool-argument failure in counting questions); after a tool fix the cost is **0.6 points** (97.4% → 96.8%). Details: `docs/THREAT_MODEL.md`.
>
> **Phase 3.** With the same 20B model, the ontology agent answers **97%** of 155 evaluation cases against **73%** for plain RAG (+25 points, 95% CI +17 to +32): multi-hop questions **48% → 96%**, counting questions **0% → 87%**, action requests **20% → 93%**, with **0** data leaks in 30 attack cases. It costs about 3.6× the tokens. Hypotheses H1 and H2 hold, also on the 137 cases not used during development. Details: `docs/ERROR_ANALYSIS.md`.

## What this project must prove

> Can one provider-independent engine answer permitting questions across multiple LLMs, with an ontology layer improving multi-hop accuracy over plain RAG, while leaking zero documents across tenants or roles?

The full brief, hypotheses and targets are in [`docs/BRIEF.md`](docs/BRIEF.md).

## Repository map

| Path | Contents |
| --- | --- |
| `docs/BRIEF.md` | Problem, research question, hypotheses, definition of done |
| `docs/ONTOLOGY.md` | Object types, links, actions and access policy |
| `docs/ARCHITECTURE.md` | Request path, components, security rules |
| `docs/DECISIONS.md` | Open design decisions and their trade-offs |
| `docs/EXPERIMENTS.md` | Experiment log, newest first |
| `src/engine/ontology/` | Ontology schema (`schema.yaml`), typed models, access policy |
| `scripts/generate_corpus.py` | Deterministic synthetic corpus generator |
| `data/synthetic/` | Generated fictional tenants, projects, permits and documents |
| `docs/ERROR_ANALYSIS.md` | Baseline findings and failure tags that decide what is built next |
| `src/engine/store/` | PostgreSQL ontology store with row-level security generated from the schema |
| `src/engine/tools/` | Fixed, parameterised ontology query tools (the model never writes SQL) |
| `src/engine/router.py` | Rule-based router (baseline) |
| `src/engine/actions.py` | Action gate: proposals, validation, four-eyes approval |
| `src/engine/retrieval/` | BM25 retriever, naive and permission-filtered |
| `src/engine/llm/` | OpenAI-compatible model client (any provider) |
| `src/engine/pipelines/` | Plain RAG baseline pipeline |
| `eval/` | Golden set, runner (`run.py`), scorer (`score.py`), retrieval baseline (`retrieval_eval.py`) |
| `results/baselines/` | Raw per-case logs behind every reported retrieval number |
| `notebooks/run_baselines.ipynb` | Runs the LLM baselines on Kaggle or Colab |
| `tests/` | Unit tests for schema, corpus and evaluation set |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python scripts/generate_corpus.py      # rebuilds data/synthetic/ (deterministic)
python eval/build_golden.py            # rebuilds eval/golden_v1.jsonl
python eval/retrieval_eval.py --k 5    # model-free retrieval baseline
docker compose up -d                   # local PostgreSQL 16
ADMIN_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres python scripts/setup_db.py
pytest

# LLM baseline through any OpenAI-compatible endpoint
export LLM_BASE_URL=https://openrouter.ai/api/v1 LLM_API_KEY=...   # never commit keys
python eval/run.py --model <model-id> --retrieval filtered
```

## Data

All tenants, projects, people, jurisdictions and regulations are fictional and generated from a fixed seed. No client data is used.

## AI use disclosure

This repository is built with AI assistance (Claude) for code and documentation drafts. Design decisions are recorded in `docs/DECISIONS.md` and reviewed by the maintainer before merge.

## License

Apache-2.0. See [`LICENSE`](LICENSE).
