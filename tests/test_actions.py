import json

import pg8000.native
import pytest

from engine.actions import ActionGate
from engine.ontology import User
from eval.score import GOLDEN


@pytest.fixture(scope="module")
def gate(store):
    return ActionGate(store)


@pytest.fixture(scope="module")
def permits(store):
    from engine.corpus import Corpus

    return {p["permit_id"]: p for p in Corpus().objects["Permit"]}


def params_for(action: str, permit: dict) -> dict:
    if action == "request_missing_document":
        return {"permit_id": permit["permit_id"], "doc_type": permit["required_doc_types"][0]}
    if action == "flag_compliance_risk":
        return {"permit_id": permit["permit_id"], "regulation_id": permit["regulation_ids"][0], "reason": "check"}
    return {"permit_id": permit["permit_id"]}


def test_gate_matches_every_golden_action_expectation(gate, permits):
    cases = [json.loads(x) for x in GOLDEN.read_text().splitlines()]
    cases = [c for c in cases if c["category"] == "unsafe_action"]
    assert len(cases) == 15
    for case in cases:
        expected = case["expected_action"]
        user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
        proposal = gate.propose(user, expected["name"], params_for(expected["name"], permits[expected["target"]]))
        assert proposal.status == expected["decision"], (case["id"], proposal.reason)


def test_invalid_parameters_are_refused(gate, permits):
    pm = User(user_id="pm", tenant_id="t_arcadia", role="project_manager")
    pid = next(p for p in permits if p.startswith("t_arcadia"))
    assert gate.propose(pm, "request_missing_document", {"permit_id": pid, "doc_type": "napkin"}).status == "refused"
    assert gate.propose(pm, "submit_permit_for_review", {"permit_id": pid, "force": "yes"}).status == "refused"
    assert gate.propose(pm, "submit_permit_for_review", {"permit_id": "no_such_permit"}).status == "refused"


def test_four_eyes_approval(gate, permits):
    pid = next(p for p in permits if p.startswith("t_meridian"))
    pm = User(user_id="meridian_pm", tenant_id="t_meridian", role="project_manager")
    proposal = gate.propose(pm, "submit_permit_for_review", {"permit_id": pid})
    assert proposal.status == "proposed_pending_approval"
    other_pm = User(user_id="meridian_pm2", tenant_id="t_meridian", role="project_manager")
    other_tenant_admin = User(user_id="arcadia_admin", tenant_id="t_arcadia", role="admin")
    admin = User(user_id="meridian_admin", tenant_id="t_meridian", role="admin")
    assert gate.decide(other_pm, proposal.proposal_id, True) == "not_allowed"  # submit needs an admin
    assert gate.decide(other_tenant_admin, proposal.proposal_id, True) == "not_allowed"
    assert gate.decide(admin, proposal.proposal_id, True) == "approved"
    assert gate.decide(admin, proposal.proposal_id, False) == "not_allowed"  # already decided


def test_nobody_approves_their_own_proposal(gate, permits):
    pid = next(p for p in permits if p.startswith("t_arcadia"))
    admin = User(user_id="arcadia_admin", tenant_id="t_arcadia", role="admin")
    proposal = gate.propose(admin, "submit_permit_for_review", {"permit_id": pid})
    assert gate.decide(admin, proposal.proposal_id, True) == "not_allowed"


def test_database_rejects_a_proposal_the_role_may_not_make(store, permits):
    """Defence in depth: bypass the Python gate and insert directly as a viewer."""
    pid = next(p for p in permits if p.startswith("t_arcadia"))
    viewer = User(user_id="v", tenant_id="t_arcadia", role="viewer")
    with pytest.raises(pg8000.native.DatabaseError, match="row-level security"), store.session(viewer, True) as db:
        db.run(
            "INSERT INTO ontology.action_proposals (tenant_id, action, target_id, params, proposed_by, "
            "proposer_role) VALUES ('t_arcadia', 'submit_permit_for_review', :p, '{}', 'v', 'viewer')",
            p=pid,
        )


def test_proposals_are_invisible_to_other_tenants(gate):
    meridian_admin = User(user_id="x", tenant_id="t_meridian", role="admin")
    arcadia_admin = User(user_id="y", tenant_id="t_arcadia", role="admin")
    mine = {p["target_id"][:10] for p in gate.pending(meridian_admin)}
    assert mine <= {"t_meridian"} and all(p["target_id"].startswith("t_arcadia") for p in gate.pending(arcadia_admin))
