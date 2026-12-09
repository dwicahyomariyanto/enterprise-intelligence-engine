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
