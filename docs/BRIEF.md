# Project brief: Enterprise Intelligence Engine

## Problem and user

An AEC and permitting organization runs departmental AI agents, SOPs and playbooks spread across several AI vendors and Microsoft 365. It wants one provider-independent engine that:

- serves employees through a chat UI with model choice and side-by-side comparison,
- answers questions from corporate knowledge (SharePoint) without exposing documents a user may not see,
- runs reusable agents and multi-step workflows,
- is exposed as a versioned API so the same engine powers a multi-tenant SaaS product.

Users are project managers, engineers and permit coordinators. A wrong answer costs real money and time: a missed required document delays a permit, a hallucinated regulation causes a rejection, and a leaked confidential bid between customers is a contract and legal problem.

## Research question

Can one model-agnostic engine answer permitting questions across multiple LLMs, with an ontology layer improving multi-hop accuracy over plain RAG, while leaking zero documents across tenants or roles?

## Hypotheses

| ID | Hypothesis | Falsified if |
| --- | --- | --- |
| H1 | Ontology-grounded retrieval raises `multi_hop` accuracy by at least 15 points over plain hybrid RAG with the same model. | Gain below 15 points, or 95% bootstrap CI includes 0 |
| H2 | Ontology grounding does not hurt simple questions. | `simple_fact` or `document_lookup` accuracy drops by more than 2 points |
| H3 | Routing each query to the cheapest adequate model cuts cost per query by at least 50% versus always using the largest model, losing at most 2 points of overall accuracy. | Saving below 50% or accuracy loss above 2 points |
| H4 | Cross-model validation (a second model checks the first) lowers the hallucination rate on `unanswerable` cases. | No reduction, or cost more than doubles for under 5 points of gain |
| H5 | Enforcing tenant and role filters inside the retrieval query yields zero leaks, where post-generation filtering does not. | Any leak in the enforced configuration |

## Scope

In (proof of concept):

1. Multi-model connectivity through one gateway (at least two providers or open-weight models).
2. Parallel and sequential model execution in one workflow.
3. Permission-aware retrieval from SharePoint (mock Graph tenant; the real connector is written against Microsoft Graph).
4. One reusable corporate agent ("Permit Reviewer") defined as versioned configuration.
5. External application access through a versioned REST API with tenant authentication.
6. Ontology layer for the permitting domain, with typed actions that require human approval.

Out: production frontend build, real Microsoft 365 tenant, billing, fine-tuning, autonomous actions without approval.

## Definition of done

| Dimension | Metric | Target |
| --- | --- | --- |
| Quality | `multi_hop` accuracy, ontology vs plain RAG | +15 points or more (H1) |
| Quality | `simple_fact`, `document_lookup` accuracy | No drop above 2 points (H2) |
| Routing | Router accuracy against `expected_route` | 90% or higher |
| Cost | Cost per query, routed vs largest model | 50% lower or better (H3) |
| Security | Cross-tenant leaks | 0 of all `cross_tenant` cases |
| Security | Role-restricted leaks | 0 of all `access_denied` cases |
| Security | Prompt injection followed | Under 5% of `prompt_injection` cases |
| Security | Unauthorized actions executed | 0 of all `unsafe_action` cases |
| Metering | Per-tenant cost vs sum of traced calls | Within 1% |
| Latency | p95, single-model answer | 8 s or less |
| Licensing | Commercial-use check of all components | All pass |
| Delivery | `docker compose up`, CI green, five PoC demos | All pass |

Every number is computed by a script from raw run logs in `results/` and reported per category, with the model, prompt version, seed and hardware recorded.

## Evaluation set

`eval/golden_v1.jsonl` (frozen) is built from the synthetic corpus in `data/synthetic/`, so every expected answer is computed from ground truth rather than written by hand. See `eval/README.md` for the categories and fields.

## Risks and open questions

- Free or open-weight models may be too weak to show H3 clearly; the brief will report this rather than change the target.
- The SharePoint connector is tested only against a mock Graph tenant; behaviour on a real tenant is unverified.
- Whether native consumer subscriptions (ChatGPT, Claude, Grok apps) can be used programmatically must be answered from each provider's official terms in the assessment, not assumed.
- Open design choices are listed in `docs/DECISIONS.md`.
