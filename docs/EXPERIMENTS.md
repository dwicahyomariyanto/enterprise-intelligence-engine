# Experiment log

One row per run, newest first. Results are per category and come from `results/` logs produced by scripts; no number is typed by hand.

| Date | Change | Hypothesis | Result (per category) | Cost / latency | Decision |
| --- | --- | --- | --- | --- | --- |
| 2026-12-09 | Retrieval baseline: BM25 plain RAG, naive vs permission-filtered, k=5 and k=10 | Filtering before ranking removes protected text from context (H5, retrieval level) | Protected text in context: naive 30/30, filtered 0/30. Recall@5: document_lookup 100%, simple_fact 65%, multi_hop 47%, aggregation 0%. Injected docs in context: 37% of cases | No model calls | Keep filtered mode; ontology queries needed for aggregation and multi-hop (F2, F3) |
| 2026-12-08 | Golden set v1 frozen (155 cases, 9 categories) | Evaluation exists before the system | No system run yet | — | Baselines next (Phase 2) |
