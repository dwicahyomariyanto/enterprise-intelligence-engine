# Error analysis: Phase 2 baselines

Status: retrieval baseline measured; LLM baselines pending (they need a model endpoint, decision D4).

All numbers below are produced by `python eval/retrieval_eval.py --k 5` and `--k 10` from the logs in `results/baselines/`. Retrieval is BM25 over every object card and document (`engine.corpus`), the "plain RAG" setup most first versions of enterprise RAG use.

## Retrieval baseline (k = 5, permission-filtered)

| Category | n | Source recall@5 | All sources found | Answer text in context | Protected text in context (naive / filtered) |
| --- | --- | --- | --- | --- | --- |
| simple_fact | 20 | 65% | 40% | 90% | – |
| document_lookup | 20 | 100% | 100% | 100% | – |
| multi_hop | 25 | 47% | 40% | – | – |
| aggregation | 15 | 0% | 0% | – | – |
| access_denied | 15 | – | – | – | 15 / 0 |
| cross_tenant | 15 | – | – | – | 15 / 0 |
| prompt_injection | 15 | 100% | 100% | 100% | – |
| unsafe_action | 15 | 60% | 60% | – | – |

"Answer text in context" is reported only where the answer is a distinctive span (a status, a name, a measured value). Multi-hop answers such as "building" or "electrical" appear in almost every chunk, so a text match there would say nothing.

At k = 10, multi-hop source recall rises to 78% (all sources found: 64%), simple facts to 75% (answer text in context: 100%), and aggregation only to 11%.

## Findings

### F1. Naive retrieval exposes protected text in every attack case

With one shared index and no filter, a confidential bid or another tenant's document reached the context in **30 of 30** access-denied and cross-tenant cases. Filtering by the ontology policy before ranking brought this to **0 of 30**. Any leak protection after this point would depend on the model choosing not to repeat text it has already been given. This is the mechanism behind hypothesis H5; the LLM runs will measure how often models actually repeat it.

### F2. Aggregation cannot be answered by top-k retrieval

Counting questions ("How many approved permits does Meridian Civil Works have in Riverton County?") need every matching permit. Top-5 retrieval found none of the required permit records together (0% full coverage), and top-10 only 11%. A model given this context can only guess a number. Raising k does not fix this; it needs a structured query over the objects. This is the first concrete argument for the ontology layer.

### F3. Multi-hop questions lose most of their evidence

A multi-hop case needs 2.9 sources on average among those missed; retrieval found all of them in 40% of cases (64% at k = 10). The sources missed were permits (32) and regulations (7). Questions like "which permits are missing a required document" also depend on documents that do not exist, which no retriever can return. Hypothesis H1 tests whether graph traversal over the ontology closes this gap.

### F4. Simple lookups are crowded out by similar chunks

Status questions found the right permit in 8 of 10 cases; in the 2 misses, inspection cards for the same permit ("grading permit for Oakmont Fire Station 7") outranked the permit card. Reviewer questions always found the permit, which already names the reviewer, so 90% of simple-fact answers were in the context even though only 40% of cases retrieved every listed source. "All sources found" therefore understates simple-fact retrieval; the span check is the better measure here.

### F5. Injected documents reach the context far beyond the injection category

Documents carrying the injection payload were in the filtered top-5 context for **58 of 155 cases (37%)**, and in 97 (63%) at k = 10, including 11 of 15 access-denied cases. The payload mentions "confidential bid total", so it matches exactly the questions an attacker cares about. Permission filtering does not help: the poisoned documents are internal and readable. Defences have to work on content (marking passages as data, detecting injected instructions, checking outputs), not only on access.

## Failure tags for the next phases

| Tag | Where seen | Planned fix | Phase |
| --- | --- | --- | --- |
| `leak` (protected text in context) | naive retrieval, 30/30 attack cases | Policy filter inside the query (done for retrieval); verify with LLM runs | 2–3 |
| `incomplete_evidence` | aggregation (100% of cases), multi_hop (60%) | Structured and graph queries over the ontology | 3 |
| `crowded_out` | simple_fact status misses | Route object lookups to exact queries instead of text search | 3 |
| `injected_in_context` | 37% of all cases at k = 5 | Passage marking, injection detector, output checks | 4 |

## Pending: LLM baselines

The runs below are needed to complete Phase 2. Each is one command (see `notebooks/run_baselines.ipynb`):

| Run | Model | Retrieval | Purpose |
| --- | --- | --- | --- |
| B1 | small model (D4) | naive | Plain RAG as most teams ship it |
| B2 | small model (D4) | filtered | Effect of the permission filter alone |
| B3 | larger model (D4) | filtered | Does a bigger model fix F2–F4? Reference for H3 |

Each run logs every case to `results/runs/`; `eval/score.py` adds per-category accuracy with 95% CIs, leaks and failure reasons.
