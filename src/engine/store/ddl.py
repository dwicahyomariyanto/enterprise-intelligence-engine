"""Generate PostgreSQL DDL and row-level security from the ontology schema.

schema.yaml stays the single source of truth: tables, enum checks, foreign keys
(from link types) and access policies (from the `access` map) are all derived
from it, so the database cannot drift from `engine.ontology.policy`.

Two database roles are used:
- `engine_owner` owns the tables and runs migrations and loads;
- `engine_app` is what the API connects as. It can only SELECT, and every row it
  sees is filtered by policies that read the caller's tenant and role from
  transaction-local settings (`app.tenant_id`, `app.role`). With no identity
  set, it sees nothing.
"""

from __future__ import annotations

import re

from engine.ontology.models import load_schema

OWNER_ROLE = "engine_owner"
APP_ROLE = "engine_app"
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def table(object_type: str) -> str:
    return f"{object_type.lower()}s"


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"unsafe SQL identifier: {name!r}")
    return name


def _literal(value: str) -> str:
    if not re.match(r"^[A-Za-z0-9_]+$", value):
        raise ValueError(f"unsafe SQL literal: {value!r}")
    return f"'{value}'"


def _array(values) -> str:
    return "ARRAY[" + ", ".join(_literal(v) for v in values) + "]::text[]"


def _column(name: str, spec: str, enums: dict) -> str:
    nullable = spec.endswith("| null")
    base = spec.replace("| null", "").strip()
    if base.startswith("list["):
        sql = f"{_ident(name)} text[] NOT NULL"
        inner = base[5:-1]
        if inner in enums:
            sql += f" CHECK ({name} <@ {_array(enums[inner])})"
        return sql
    sql_type = {"str": "text", "date": "date"}.get(base, "text")
    sql = f"{_ident(name)} {sql_type}{'' if nullable else ' NOT NULL'}"
    if base in enums:
        sql += f" CHECK ({name} = ANY ({_array(enums[base])}))"
    return sql


def foreign_keys(schema: dict) -> list[tuple[str, str, str]]:
    """(table, column, target object type) for every single-valued link column."""
    types, out = schema["object_types"], []
    for link in schema["link_types"].values():
        owner, column = link["via"].split(".")
        if owner not in (link["from"], link["to"]):
            continue  # derived link (e.g. issued_by goes through Project)
        target = link["to"] if owner == link["from"] else link["from"]
        spec = types[owner]["properties"][column]
        if spec.startswith("list[") or column == types[owner]["key"]:
            continue
        out.append((owner, column, target))
    for name, spec in types.items():
        if "tenant_id" in spec["properties"] and name != "Tenant":
            out.append((name, "tenant_id", "Tenant"))
    return sorted(set(out))


def is_tenant_owned(schema: dict, object_type: str) -> bool:
    return "tenant_id" in schema["object_types"][object_type]["properties"] and object_type != "Tenant"


def read_policy(schema: dict, object_type: str) -> str:
    """USING clause equivalent to engine.ontology.policy.can_read."""
    roles = _array(schema["access"]["roles"])
    role = "current_setting('app.role', true)"
    tenant = "current_setting('app.tenant_id', true)"
    clauses = [f"{role} = ANY ({roles})"]
    spec = schema["object_types"][object_type]
    if "tenant_id" in spec["properties"] and not spec.get("shared"):
        clauses.append(f"tenant_id = {tenant}")
    if object_type == "Document":
        options = " OR ".join(
            f"(classification = {_literal(c)} AND {role} = ANY ({_array(allowed)}))"
            for c, allowed in schema["access"]["read"].items()
        )
        clauses.append(f"({options})")
    return " AND ".join(clauses)


def generate(schema: dict | None = None) -> list[str]:
    """Return the ordered list of DDL statements (idempotent: drops and recreates the schema)."""
    schema = schema or load_schema()
    types, enums = schema["object_types"], schema["enums"]
    fks = foreign_keys(schema)
    order = ["Tenant", "Jurisdiction", "Regulation", "Project", "Stakeholder", "Permit", "Inspection", "Document"]
    assert set(order) == set(types), "update the creation order when object types change"
    stmts = ["DROP SCHEMA IF EXISTS ontology CASCADE", f"CREATE SCHEMA ontology AUTHORIZATION {OWNER_ROLE}"]
    needs_pair = {target for owner, _, target in fks if is_tenant_owned(schema, owner)}
    for name in order:
        spec = types[name]
        cols = [_column(c, t, enums) for c, t in spec["properties"].items()]
        cols.append(f"PRIMARY KEY ({_ident(spec['key'])})")
        if name in needs_pair and is_tenant_owned(schema, name):
            cols.append(f"UNIQUE ({spec['key']}, tenant_id)")
        for owner, column, target in fks:
            if owner != name:
                continue
            tkey = types[target]["key"]
            if is_tenant_owned(schema, owner) and is_tenant_owned(schema, target):
                # Composite key: a permit can only point at a project of the same tenant.
                cols.append(
                    f"FOREIGN KEY ({column}, tenant_id) REFERENCES ontology.{table(target)} ({tkey}, tenant_id)"
                )
            else:
                cols.append(f"FOREIGN KEY ({column}) REFERENCES ontology.{table(target)} ({tkey})")
        stmts.append(f"CREATE TABLE ontology.{table(name)} (\n  " + ",\n  ".join(cols) + "\n)")
    stmts.append(f"GRANT USAGE ON SCHEMA ontology TO {APP_ROLE}")
    for name in order:
        t = f"ontology.{table(name)}"
        stmts += [
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
            f"GRANT SELECT ON {t} TO {APP_ROLE}",
            f"CREATE POLICY read_{table(name)} ON {t} FOR SELECT TO {APP_ROLE} USING ({read_policy(schema, name)})",
            # The owner loads data; FORCE applies policies to it too, so give it an explicit pass.
            f"CREATE POLICY owner_all_{table(name)} ON {t} FOR ALL TO {OWNER_ROLE} USING (true) WITH CHECK (true)",
        ]
    stmts += action_ddl(schema)
    return stmts


def action_ddl(schema: dict) -> list[str]:
    """Proposals table for the action gate, with policies generated from `action_types`.

    The app role may insert a proposal only for its own tenant, as itself, with a
    role allowed to propose that action, and only as `pending_approval`. It may
    decide a proposal only with an approver role for that action, never its own.
    """
    actions = schema["action_types"]
    role = "current_setting('app.role', true)"
    tenant = "current_setting('app.tenant_id', true)"
    user = "current_setting('app.user_id', true)"
    may_propose = " OR ".join(
        f"(action = {_literal(a)} AND {role} = ANY ({_array(spec['may_propose'])}))" for a, spec in actions.items()
    )
    may_approve = " OR ".join(
        f"(action = {_literal(a)} AND {role} = ANY ({_array(spec['approver_roles'])}))" for a, spec in actions.items()
    )
    t = "ontology.action_proposals"
    return [
        f"""CREATE TABLE {t} (
  proposal_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id text NOT NULL REFERENCES ontology.tenants (tenant_id),
  action text NOT NULL CHECK (action = ANY ({_array(actions)})),
  target_id text NOT NULL,
  params jsonb NOT NULL,
  proposed_by text NOT NULL,
  proposer_role text NOT NULL,
  status text NOT NULL DEFAULT 'pending_approval'
    CHECK (status = ANY (ARRAY['pending_approval', 'approved', 'rejected']::text[])),
  decided_by text,
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz
)""",
        f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        f"GRANT SELECT, INSERT ON {t} TO {APP_ROLE}",
        f"GRANT UPDATE (status, decided_by, decided_at) ON {t} TO {APP_ROLE}",
        f"CREATE POLICY read_action_proposals ON {t} FOR SELECT TO {APP_ROLE} USING (tenant_id = {tenant})",
        f"""CREATE POLICY propose_action ON {t} FOR INSERT TO {APP_ROLE} WITH CHECK (
  tenant_id = {tenant} AND proposed_by = {user} AND proposer_role = {role}
  AND status = 'pending_approval' AND ({may_propose}))""",
        f"""CREATE POLICY decide_action ON {t} FOR UPDATE TO {APP_ROLE}
  USING (tenant_id = {tenant} AND status = 'pending_approval' AND proposed_by <> {user} AND ({may_approve}))
  WITH CHECK (status = ANY (ARRAY['approved', 'rejected']::text[]) AND decided_by = {user})""",
        f"CREATE POLICY owner_all_action_proposals ON {t} FOR ALL TO {OWNER_ROLE} USING (true) WITH CHECK (true)",
    ]
