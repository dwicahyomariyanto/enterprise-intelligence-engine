# Enterprise Intelligence Engine

A model-agnostic, ontology-grounded AI intelligence engine for architecture, engineering, construction (AEC) and permitting workflows. One versioned API serves an internal chat UI, a multi-tenant SaaS product and scheduled automations.

> **Status: Phase 1 (evaluation-first).** No system results yet. The evaluation set and synthetic corpus are built and frozen before any retrieval or agent code, so every later number is measured against the same cases.

## What this project must prove

> Can one provider-independent engine answer permitting questions across multiple LLMs, with an ontology layer improving multi-hop accuracy over plain RAG, while leaking zero documents across tenants or roles?

The full brief, hypotheses and targets are in [`docs/BRIEF.md`](docs/BRIEF.md).

## Repository map

| Path | Contents |
| --- | --- |
| `docs/BRIEF.md` | Problem, research question, hypotheses, definition of done |
| `docs/ONTOLOGY.md` | Object types, links, actions and access policy |
| `docs/DECISIONS.md` | Open design decisions and their trade-offs |
| `docs/EXPERIMENTS.md` | Experiment log, newest first |
| `src/engine/ontology/` | Ontology schema (`schema.yaml`), typed models, access policy |
| `scripts/generate_corpus.py` | Deterministic synthetic corpus generator |
| `data/synthetic/` | Generated fictional tenants, projects, permits and documents |
| `eval/` | Golden evaluation set builder and frozen `golden_v1.jsonl` |
| `tests/` | Unit tests for schema, corpus and evaluation set |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python scripts/generate_corpus.py      # rebuilds data/synthetic/ (deterministic)
python eval/build_golden.py            # rebuilds eval/golden_v1.jsonl
pytest
```

## Data

All tenants, projects, people, jurisdictions and regulations are fictional and generated from a fixed seed. No client data is used.

## AI use disclosure

This repository is built with AI assistance (Claude) for code and documentation drafts. Design decisions are recorded in `docs/DECISIONS.md` and reviewed by the maintainer before merge.

## License

Apache-2.0. See [`LICENSE`](LICENSE).
