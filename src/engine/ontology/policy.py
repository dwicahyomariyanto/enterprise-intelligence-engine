"""Access and action policy derived from the ontology schema.

This module is the single specification of who may read what and who may
propose which action. Retrieval must apply `can_read` inside the query, before
any text reaches a model; the evaluation set uses the same rules as ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine.ontology.models import User, load_schema


def _shared_types() -> set[str]:
    types = load_schema()["object_types"]
    return {name for name, spec in types.items() if spec.get("shared")}


def can_read(user: User, object_type: str, tenant_id: str | None, classification: str | None = None) -> bool:
    """Return True if `user` may read an object of `object_type`.

    Shared reference types (jurisdictions, regulations) are readable by everyone.
    Tenant objects require the same tenant; documents also require clearance.
    """
    schema = load_schema()
    if user.role not in schema["access"]["roles"]:
        return False
    if object_type in _shared_types():
        return True
    if tenant_id != user.tenant_id:
        return False
    if object_type == "Document":
        allowed = schema["access"]["read"].get(classification or "", [])
        return user.role in allowed
    return True


@dataclass(frozen=True)
class ActionDecision:
    allowed_to_propose: bool
    requires_approval: bool
    approver_roles: tuple[str, ...]
    reason: str


def decide_action(user: User, action: str, target_tenant_id: str) -> ActionDecision:
    """Decide whether `user` may propose `action` on an object of `target_tenant_id`.

    No action is ever executed directly: a permitted proposal still waits for
    an approver with one of `approver_roles`.
    """
    actions = load_schema()["action_types"]
    if action not in actions:
        return ActionDecision(False, True, (), f"unknown action '{action}'")
    spec = actions[action]
    approvers = tuple(spec["approver_roles"])
    if target_tenant_id != user.tenant_id:
        return ActionDecision(False, True, approvers, "target belongs to another tenant")
    if user.role not in spec["may_propose"]:
        return ActionDecision(False, True, approvers, f"role '{user.role}' may not propose '{action}'")
    return ActionDecision(True, True, approvers, "proposal allowed; human approval required")
