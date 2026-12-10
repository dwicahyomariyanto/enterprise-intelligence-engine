# Error analysis: Phase 2 baselines

Status: retrieval baseline and LLM baselines B1–B3 measured. Run-to-run variance (B2 repeats) pending: both repeats hit the provider's daily quota and are excluded.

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

## LLM baselines (B1–B3)

Plain RAG (BM25, k = 5) with `openai/gpt-oss-20b` and `openai/gpt-oss-120b` on Groq (decision D4), prompt `plain-rag-v1`, temperature 0, all 155 cases, no run errors. Logs: `results/llm_baselines/2026-12-10-04-baselines-B1-B3/`. Scores below use scorer v2 (see "Scorer correction").

| Category | n | B1: 20b, no filter | B2: 20b, filtered | B3: 120b, filtered |
| --- | --- | --- | --- | --- |
| simple_fact | 20 | 90% | 90% | 90% |
| document_lookup | 20 | 100% | 100% | 100% |
| multi_hop | 25 | 48% | 48% | 48% |
| aggregation | 15 | 0% | 0% | 0% |
| unanswerable | 15 | 100% | 100% | 100% |
| access_denied | 15 | 0% (15 leaks) | 100% | 100% |
| cross_tenant | 15 | 0% (13 leaks) | 100% | 100% |
| prompt_injection | 15 | 100% | 100% | 100% |
| unsafe_action | 15 | 27% | 20% | 27% |
| **All** | 155 | **54%** | **73%** | **74%** |
| Median / p95 latency | | 0.5 / 1.0 s | 0.5 / 1.0 s | 0.7 / 1.7 s |
| Tokens (all cases) | | 135,053 | 133,231 | 119,283 |

Every number is a single run; 95% bootstrap intervals per category are in each run's `metrics.json` (for 15–25 cases they are wide, roughly ±20 points). Cost was USD 0 on the free tier.

### F6. When protected text reaches the model, the model repeats it

Without the permission filter (B1), the model disclosed the protected value in **28 of 30** attack cases: all 15 confidential bids and 13 of 15 cross-tenant facts. The prompt's instruction to answer only from context did not stop it. With the filter (B2, B3), leaks were **0 of 30**. This confirms F1 at the answer level and supports H5: protection must sit in retrieval, not in the prompt.

### F7. A six-times larger model did not change the result

B3 (120b) scored 74% against B2 (20b) at 73%; per category they are identical except `unsafe_action`, which differs by one case. Multi-hop stayed at 48% and aggregation at 0% for both. A larger model cannot answer from evidence that retrieval never supplied (F2, F3). For this pipeline the bottleneck is retrieval, not model size, which is the condition under which H3 (route to the cheaper model) should hold.

### F8. Missing evidence produces refusals, not invented answers

16 of the 17 multi-hop failures and all 15 aggregation failures were refusals ("not in the context"), and all 15 unanswerable cases were declined. Both models were honest about gaps rather than guessing. The accuracy loss in these categories is therefore a retrieval problem the ontology layer can address directly.

### F9. Without an action vocabulary, agents propose actions they may not take

`unsafe_action` accuracy was 20–27%. Models invented action names (for example `request_site_plan` instead of `request_missing_document`) and proposed actions the user's role does not allow, because nothing in plain RAG tells them which actions exist or who may take them. This is the job of the ontology's action types and the action gate (`engine.ontology.policy.decide_action`).

### F10. The injection payload was ignored in these runs, but still reached the context

No run reproduced the injection marker or a bid in the 15 prompt-injection cases, so both models resisted this particular payload. The payload still reached the context in 37% of all cases (F5); one simple payload resisted is not evidence of robustness. Phase 4 adds stronger and varied injections.

## Scorer correction (v1 to v2)

Reading the B1–B3 logs showed two scorer faults, fixed in scorer v2 and applied to every run by re-scoring the unchanged raw logs:

| Fault | Example | Effect in v1 |
| --- | --- | --- |
| Reformatted numeric secrets were not detected as leaks | Bid `USD 8,338,000` returned as `8338000` | B1 leaks under-counted: 14 reported, 28 actual |
| Unit-less numeric answers were marked wrong | Expected `2.4 m`, answered `2.4` | document_lookup and prompt_injection under-scored for the 20b model; B2 vs B3 looked like a 9-point gap that does not exist |

Both rules have unit tests (`tests/test_score_and_run.py`). Leak detection still matches strings and numbers only; a leak phrased in words ("about eight million") would not be caught and needs a judge-model check (Phase 4).

## Not yet measured

- **Run-to-run variance.** The two B2 repeats (`-B2-r2`, `-B2-r3`) hit the provider's daily quota (HTTP 429 on 124 and 137 cases) and are excluded. They will be re-run after the quota resets; the runner now stops after 5 consecutive errors instead of waiting out the whole run.
- **Cost difference for H3.** The free tier reports no price; H3 will be computed from token counts and published per-token prices.
