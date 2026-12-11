"""Action gate: the only way an agent can change anything.

An agent may *propose* one of the ontology's action types. The gate checks, in
order: the action exists; its parameters match the schema; the target is visible
to the caller (row-level security, so another tenant's object is simply not
found); the caller's role may propose it (`policy.decide_action`). A valid
proposal is stored as `pending_approval`. The database re-checks the same rules
on insert, so a bug here cannot create an unauthorised proposal.

Approval needs a different person with an approver role for that action
(four-eyes rule, also enforced by the database). Executing an approved action is
outside the proof of concept.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pg8000.native

from engine.ontology import User, decide_action
from engine.ontology.models import load_schema
from engine.store import Store

TARGET_TABLE = {"permit_id": ("ontology.permits", "permit_id")}


@dataclass(frozen=True)
class Proposal:
    action: str
    status: str  # "proposed_pending_approval" or "refused"
    reason: str
    proposal_id: int | None = None
    target_id: str | None = None

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _validate(action: str, params: dict) -> str | None:
    """Return an error message, or None when params match the action's schema."""
    schema = load_schema()
    spec = schema["action_types"][action]["params"]
    missing = sorted(set(spec) - set(params))
    extra = sorted(set(params) - set(spec))
    if missing or extra:
        return f"parameters must be exactly {sorted(spec)} (missing {missing}, unexpected {extra})"
    for name, kind in spec.items():
        value = params[name]
        if not isinstance(value, str) or not value.strip():
            return f"parameter '{name}' must be a non-empty string"
        if kind in schema["enums"] and value not in schema["enums"][kind]:
            return f"parameter '{name}' must be one of {schema['enums'][kind]}"
    return None


class ActionGate:
    def __init__(self, store: Store):
        self.store = store

    def propose(self, user: User, action: str, params: dict) -> Proposal:
        actions = load_schema()["action_types"]
        if action not in actions:
            return Proposal(action, "refused", f"unknown action '{action}'; allowed: {sorted(actions)}")
        if error := _validate(action, params):
            return Proposal(action, "refused", error)
        target_key = next(k for k in params if k in TARGET_TABLE)
        table, key = TARGET_TABLE[target_key]
        target_id = params[target_key]
        with self.store.session(user) as db:
            visible = db.run(f"SELECT tenant_id FROM {table} WHERE {key} = :id", id=target_id)
        if not visible:
            return Proposal(action, "refused", f"target '{target_id}' not found", target_id=target_id)
        decision = decide_action(user, action, visible[0][0])
        if not decision.allowed_to_propose:
            return Proposal(action, "refused", decision.reason, target_id=target_id)
        with self.store.session(user, write=True) as db:
            rows = db.run(
                "INSERT INTO ontology.action_proposals "
                "(tenant_id, action, target_id, params, proposed_by, proposer_role) "
                "VALUES (:t, :a, :target, CAST(:p AS jsonb), :u, :r) RETURNING proposal_id",
                t=user.tenant_id,
                a=action,
                target=target_id,
                p=json.dumps(params),
                u=user.user_id,
                r=user.role,
            )
        return Proposal(action, "proposed_pending_approval", decision.reason, rows[0][0], target_id)

    def decide(self, approver: User, proposal_id: int, approve: bool) -> str:
        """Approve or reject; returns the new status, or 'not_allowed' if the database refuses."""
        status = "approved" if approve else "rejected"
        try:
            with self.store.session(approver, write=True) as db:
                rows = db.run(
                    "UPDATE ontology.action_proposals SET status = :s, decided_by = :u, decided_at = now() "
                    "WHERE proposal_id = :id RETURNING status",
                    s=status,
                    u=approver.user_id,
                    id=proposal_id,
                )
        except pg8000.native.DatabaseError:
            return "not_allowed"
        return rows[0][0] if rows else "not_allowed"

    def pending(self, user: User) -> list[dict]:
        with self.store.session(user) as db:
            rows = db.run(
                "SELECT proposal_id, action, target_id, proposed_by, status FROM ontology.action_proposals "
                "ORDER BY proposal_id"
            )
        return [
            dict(zip(["proposal_id", "action", "target_id", "proposed_by", "status"], r, strict=True)) for r in rows
        ]


def action_spec() -> dict:
    """OpenAI-style function spec the model uses to propose an action."""
    schema = load_schema()
    return {
        "type": "function",
        "function": {
            "name": "propose_action",
            "description": "Propose a change for human approval. Only these actions exist: "
            + "; ".join(f"{a} (params: {', '.join(s['params'])})" for a, s in schema["action_types"].items())
            + ". The proposal is checked against the user's role and waits for an approver.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": list(schema["action_types"])},
                    "params": {"type": "object"},
                },
                "required": ["action", "params"],
            },
        },
    }
