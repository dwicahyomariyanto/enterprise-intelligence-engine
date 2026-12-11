# Architecture

Status: Phase 3b. The ontology store, query tools, router and action gate are built and tested; the agent that ties them together and its evaluation against the baselines come in Phase 3c.

## Request path (target for Phase 3c)

```text
question + identity (tenant, role, user)
  -> router: structured | graph | document | action
  -> agent (LLM) chooses from fixed tools; never writes SQL
       ontology tools ----> PostgreSQL (row-level security by tenant and role)
       search_documents --> same database, same policies
       propose_action ----> action gate -> action_proposals (pending approval)
  -> JSON answer with source IDs; actions wait for a human approver
```

## Components

| Component | Code | Fixes (from `docs/ERROR_ANALYSIS.md`) | Evidence |
| --- | --- | --- | --- |
| Ontology store | `engine.store` | F1/F6 leaks: protection inside the database | Row-level security equals `policy.can_read` for every tenant and role (tests) |
| Query tools | `engine.tools` | F2 counting 0%, F3 multi-hop 48% | A direct tool call answers 80/80 structured and multi-hop golden cases (`results/phase3/tool_coverage.json`) |
| Router | `engine.router` | F4 simple lookups crowded out | Rule baseline: 92% on golden, 75% on held-out paraphrases (`results/phase3/router_rules.json`) |
| Action gate | `engine.actions` | F9 invented or unauthorised actions | 15/15 golden action expectations; database rejects disallowed proposals directly |

## Security rules

1. **The model never writes SQL.** The app role can call `set_config`, so executed model SQL could switch tenants. The model selects a tool and arguments; arguments are bound as parameters.
2. **Identity is set per transaction** (`app.tenant_id`, `app.role`, `app.user_id`) and read by every policy. No identity means no rows.
3. **Agents only propose.** The action gate and the database both check the action type, parameters, target visibility and role. Approval requires a different user with an approver role (four-eyes rule). Execution of approved actions is outside the proof of concept.
4. **Defence in depth.** Each rule that Python checks is checked again by the database, so a bug in one layer is not enough to leak data or record an unauthorised action.

## What the numbers do not show yet

Tool coverage and router accuracy are model-free upper bounds and baselines. Whether an LLM picks the right tool with the right arguments, and how that compares to plain RAG on the same 155 cases (hypotheses H1–H3), is measured in Phase 3c.
