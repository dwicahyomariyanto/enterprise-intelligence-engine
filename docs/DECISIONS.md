# Design decisions

Each decision lists the options, the trade-off and a recommendation. The maintainer decides; the chosen option and the reason are recorded here before the code that depends on it is merged.

| ID | Decision | Status |
| --- | --- | --- |
| D1 | Ontology store | Decided 2026-12-10 |
| D2 | Vector store | Decided 2026-12-10 |
| D3 | Orchestration framework | Decided 2026-12-10 |
| D4 | Models used in experiments | Decided 2026-12-10 |
| D5 | Chat frontend to recommend | Deferred to license review (Phase 5) |
| D6 | Authentication in the PoC | Decided 2026-12-10 |

## D1: Ontology store

| Option | For | Against |
| --- | --- | --- |
| PostgreSQL tables + recursive SQL | One database for objects, vectors and permissions; row-level security per tenant | Multi-hop queries are more verbose than a graph query language |
| Neo4j | Natural graph queries (Cypher) | Second database to secure and run; Community Edition is GPLv3, so its license must be reviewed for a commercial product |
| In-memory graph (NetworkX) | Fastest to build | No persistence or tenant isolation; not credible for SaaS |

Recommendation: PostgreSQL. Tenant isolation and permission filters then live in one place, which H5 depends on.

**Decision (2026-12-10, approved by the maintainer):** PostgreSQL.

## D2: Vector store

| Option | For | Against |
| --- | --- | --- |
| pgvector | Same database as D1; permission filter and vector search in one SQL query | Fewer tuning options at very large scale |
| Qdrant | Strong filtering, scales well | Permissions must be synchronised across two stores |

Recommendation: pgvector, for the same reason as D1.

**Decision (2026-12-10, approved by the maintainer):** pgvector.

## D3: Orchestration framework

| Option | For | Against |
| --- | --- | --- |
| LangGraph | Parallel and sequential steps as an explicit graph; checkpoints; human-in-the-loop | Framework lock-in; versions change quickly |
| Own small workflow runner | Full control, easy to test | More code to maintain |

Recommendation: LangGraph behind a thin interface, so the runner can be replaced without touching agents.

**Decision (2026-12-10, approved by the maintainer):** LangGraph behind a thin interface.

## D4: Models used in experiments

**Decision (2026-12-10, approved by the maintainer):** Groq free tier, `openai/gpt-oss-20b` as the small model (B1, B2) and `openai/gpt-oss-120b` as the large model (B3).

| Considered | Outcome |
| --- | --- |
| OpenRouter free models | Rejected: 50 free-model requests per day without a credit purchase; Phase 2 needs about 775 |
| Groq `llama-3.1-8b-instant` | Not available on the maintainer's account (HTTP 404, request `2026-12-10-02`) |
| Groq `openai/gpt-oss-20b` + `openai/gpt-oss-120b` | Chosen: available, Apache-2.0, same model family so B2 vs B3 isolates model size |

Smoke test (request `2026-12-10-03`, 8 cases each): both models returned valid JSON on every case; 7 of 8 correct; median latency 0.3 s (20b) and 0.6 s (120b); about 750 tokens per case.

## D5: Chat frontend to recommend

| Option | For | Against |
| --- | --- | --- |
| Open WebUI | Mature, multi-model chat, OpenAI-compatible backends | Recent versions use a custom license with branding conditions; must be checked against the client's white-label plans |
| LibreChat | Multi-provider, agents, MIT license | Heavier deployment |

Recommendation: decide after reading both current licenses in full; record the finding in `THIRD_PARTY_LICENSES.md`.

**Status (2026-12-10, approved by the maintainer):** deferred until the license review in Phase 5.

## D6: Authentication in the PoC

| Option | For | Against |
| --- | --- | --- |
| Microsoft Entra ID (real) | What the client uses | Needs a tenant the maintainer may not have |
| Local OIDC/JWT issuer mimicking Entra claims | Runs anywhere; tests tenant and role claims | Must be swapped for Entra ID in production |

Recommendation: local issuer with the same claim names as Entra ID (tenant ID, roles), documented as a stand-in.

**Decision (2026-12-10, approved by the maintainer):** local issuer with Entra ID claim names.

## D7: Prompt-injection detector

| Option | For | Against |
| --- | --- | --- |
| Llama Prompt Guard 2 86M (Groq) | Multilingual; caught the Indonesian attacks; on the account | Llama 4 Community License (conditions, not Apache-2.0); misses indirect requests |
| Llama Prompt Guard 2 22M | Smaller, cheaper | Missed all Indonesian attacks (0/5) |
| No detector | No licence question | fake_system attacks still succeed in 2/5 (run S1) |

Measured on 98 documents (`results/llm_baselines/2026-12-15-16-detector-prompt-guard/`): 86M precision 0.94, recall 0.64; 22M precision 0.96, recall 0.53. Both flag every overt override and none of the 38 clean corpus documents; both miss requests phrased as ordinary business instructions (exfiltration links, actions, lookups), which the other defences cover.

Recommendation: 86M, used to mark documents at ingestion (not to delete them), threshold 0.5 fixed before the run.

**Decision (2026-12-15, proposed; the maintainer decides when reviewing PR #8).**
