# Ontology: permitting domain v1

The ontology is the engine's model of the business: what exists (object types), how things relate (link types), and the only changes an agent may propose (action types). The source of truth is [`src/engine/ontology/schema.yaml`](../src/engine/ontology/schema.yaml); typed models live in `models.py` and access rules in `policy.py`.

## Why an ontology layer

Plain RAG retrieves text chunks by similarity. Permitting questions are usually about relations: which permits of a project lack a required document, which regulations govern a permit, who reviews permits with failed inspections. The ontology lets the engine answer the relational part with exact traversals and use documents as evidence attached to objects. Hypotheses H1 and H2 in `docs/BRIEF.md` measure whether this helps.

## Object types

| Type | Scope | Key properties |
| --- | --- | --- |
| Tenant | Tenant | name |
| Jurisdiction | Shared | name |
| Regulation | Shared | code, jurisdiction, permit types it applies to, summary |
| Project | Tenant | jurisdiction, project type |
| Permit | Tenant | project, type, status, dates, reviewer, regulations, required document types |
| Inspection | Tenant | permit, date, result, notes |
| Stakeholder | Tenant | name, role |
| Document | Tenant | project, supported permits, document type, classification, body |

## Links

```text
Project --located_in--> Jurisdiction
Project --requires--> Permit --governed_by--> Regulation
                         |--reviewed_by--> Stakeholder
                         |--inspected_in--> Inspection
Document --supports--> Permit
Document --belongs_to--> Project
```

## Access policy

- Every tenant object is readable only by users of the same tenant.
- Jurisdictions and regulations are shared reference data.
- Documents also need clearance: `internal` for all roles, `confidential` for `admin` and `project_manager` only.
- Retrieval applies these rules inside the database query, before text reaches any model.

## Actions

| Action | May propose | Approver |
| --- | --- | --- |
| `request_missing_document` | admin, project_manager, engineer | admin, project_manager |
| `flag_compliance_risk` | admin, project_manager, engineer | admin, project_manager |
| `submit_permit_for_review` | admin, project_manager | admin |

Agents only propose actions. Every proposal is validated against its parameters and waits for a human approver; nothing executes on the model's word alone.

## Storage (PostgreSQL, decision D1)

`engine.store` generates the database from `schema.yaml`, so tables, checks and access rules cannot drift from the ontology:

| Ontology element | Database form |
| --- | --- |
| Object type | One table in schema `ontology` (`permits`, `documents`, ...) |
| Enum | `CHECK` constraint; for example a permit status outside the six allowed values is rejected |
| Link with a single-valued key | Foreign key. Between two tenant-owned types it is composite (`project_id, tenant_id`), so a permit cannot point at another tenant's project |
| Access policy | Row-level security policy per table, generated from the same `access` map that `policy.py` reads |

### Who can see what

The engine connects as `engine_app`, a role that can only read and can never bypass row-level security. At the start of each request it sets the caller's tenant and role for that transaction only:

```sql
SELECT set_config('app.tenant_id', :tenant, true), set_config('app.role', :role, true);
```

Every policy reads those settings. A query with no identity set returns no rows; an unknown role returns no rows. Tests compare, for every tenant and role (plus an unknown role and a non-existent tenant), the rows each table returns with what `policy.can_read` allows; they must be identical.

### Design rule for later phases

`engine_app` can call `set_config` itself. Model-generated SQL must therefore **never** be executed as-is: an injected `set_config('app.tenant_id', ...)` would switch tenants. Phase 3 queries the ontology only through fixed, parameterised query functions; the model chooses a function and its arguments, never the SQL text.
