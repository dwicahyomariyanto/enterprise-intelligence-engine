# Experiment log

One row per run, newest first. Results are per category and come from `results/` logs produced by scripts; no number is typed by hand.

| Date | Change | Hypothesis | Result (per category) | Cost / latency | Decision |
| --- | --- | --- | --- | --- | --- |
| 2026-12-10 | Scorer v2: numeric leak detection, unit-less numeric answers; all runs re-scored from unchanged logs | Scorer v1 mis-scored formatted numbers | B1 leaks 14 → 28; B2 73% (was 65%); B3 74% (unchanged) | – | Keep v2; string-only leak check remains a known limit |
| 2026-12-10 | LLM baselines B1–B3: plain RAG, gpt-oss-20b (naive, filtered) and gpt-oss-120b (filtered), Groq | Filter stops leaks (H5); bigger model does not fix missing evidence | B1 54% with 28/30 leaks; B2 73%, 0 leaks; B3 74%, 0 leaks. multi_hop 48% and aggregation 0% for both models. unsafe_action 20–27% | p50 0.5 s (20b), 0.7 s (120b); ~860 tokens per case; USD 0 (free tier) | Proceed to Phase 3 (ontology queries, action gate). B2 repeats failed on quota: re-run |
| 2026-12-09 | Retrieval baseline: BM25 plain RAG, naive vs permission-filtered, k=5 and k=10 | Filtering before ranking removes protected text from context (H5, retrieval level) | Protected text in context: naive 30/30, filtered 0/30. Recall@5: document_lookup 100%, simple_fact 65%, multi_hop 47%, aggregation 0%. Injected docs in context: 37% of cases | No model calls | Keep filtered mode; ontology queries needed for aggregation and multi-hop (F2, F3) |
| 2026-12-08 | Golden set v1 frozen (155 cases, 9 categories) | Evaluation exists before the system | No system run yet | — | Baselines next (Phase 2) |
