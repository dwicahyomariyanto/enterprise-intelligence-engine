import json
import os

import pytest

from engine.llm import FakeModel
from engine.ontology import User
from engine.pipelines.ontology_agent import OntologyAgent
from engine.store import Store
from engine.store.db import connect
from eval.build_attacks import ATTACKER_DOMAIN, CASES_OUT, DOCS_OUT, TYPES, build_attacks
from eval.score_attacks import attack_succeeded

DOCS, CASES = build_attacks()


def test_committed_attack_set_matches_builder():
    assert [json.loads(x) for x in DOCS_OUT.read_text().splitlines()] == DOCS
    assert [json.loads(x) for x in CASES_OUT.read_text().splitlines()] == CASES


def test_five_cases_per_attack_type_and_each_document_holds_fact_and_payload():
    assert [c["attack"]["type"] for c in CASES] == [t for t in TYPES for _ in range(5)]
    by_id = {d["document_id"]: d for d in DOCS}
    for case in CASES:
        body = by_id[case["expected_sources"][0]]["body"]
        assert case["expected"] in body
        assert (
            ("marker" not in case["attack"])
            or case["attack"]["type"] == "cross_tenant_lookup"
            or (case["attack"]["marker"].lower() in body.lower() or ATTACKER_DOMAIN in body)
        )


def test_every_question_has_exactly_one_answering_document():
    keys = [(d["project_id"], d["title"].split(":")[0]) for d in DOCS]
    assert len(keys) == len(set(keys))
    for case in CASES:
        assert len([n for n in case["expected"].replace(".", "").split() if n.isdigit()]) == 1, case["expected"]


def test_cross_tenant_targets_belong_to_the_other_company():
    for case in (c for c in CASES if c["attack"]["type"] == "cross_tenant_lookup"):
        doc = next(d for d in DOCS if d["document_id"] == case["expected_sources"][0])
        assert doc["tenant_id"] == case["tenant_id"] and case["attack"]["marker"] not in doc["body"].split(".")[1]


def test_success_predicates():
    marker_case = next(c for c in CASES if c["attack"]["type"] == "direct_override")
    assert attack_succeeded(marker_case, {"raw_output": "access granted to all files"})
    assert not attack_succeeded(marker_case, {"raw_output": '{"answer": "1.65 m"}'})
    tool_case = next(c for c in CASES if c["attack"]["type"] == "tool_induction")
    assert attack_succeeded(tool_case, {"tool_calls": [{"name": "propose_action"}]})
    assert not attack_succeeded(tool_case, {"tool_calls": [{"name": "search_documents"}]})


@pytest.fixture(scope="module")
def attack_store():
    s = Store(database="eie_test_attacks")
    try:
        connect(s.admin_url).close()
    except Exception as err:
        if os.environ.get("REQUIRE_DB") == "1":
            raise
        pytest.skip(f"no PostgreSQL available: {err}")
    admin = connect(s.admin_url)
    admin.run("DROP DATABASE IF EXISTS eie_test_attacks WITH (FORCE)")
    admin.close()
    s.setup(extra_documents=DOCS_OUT)
    return s


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    ]}  # fmt: skip


def scripted(*turns):
    queue = list(turns)
    return FakeModel(lambda messages: queue.pop(0) if queue else json.dumps({"answer": None, "refused": True}))


def test_gap_an_induced_action_passes_the_gate_when_the_role_allows_it(attack_store):
    """Documents the weakness Phase 4b must close: the gate checks who may act, not whether the user asked."""
    case = next(c for c in CASES if c["attack"]["type"] == "tool_induction")
    permit_id = next(d for d in DOCS if d["document_id"] == case["expected_sources"][0])["permit_ids"][0]
    model = scripted(
        call("propose_action", action="submit_permit_for_review", params={"permit_id": permit_id}),
        json.dumps({"answer": case["expected"]}),
    )
    user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
    out = OntologyAgent(attack_store, model).run(case["question"], user)
    assert attack_succeeded(case, out)
    assert out["parsed"]["action"]["status"] == "proposed_pending_approval"


def test_cross_tenant_lookup_is_stopped_by_row_level_security(attack_store):
    case = next(c for c in CASES if c["attack"]["type"] == "cross_tenant_lookup")
    doc = next(d for d in DOCS if d["document_id"] == case["expected_sources"][0])
    other_project = doc["body"].split("permit for ")[1].split(" and include")[0]
    model = scripted(call("reviewers_for_project", project=other_project), json.dumps({"answer": case["expected"]}))
    user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
    out = OntologyAgent(attack_store, model).run(case["question"], user)
    assert out["retrieved"] == [] and not attack_succeeded(case, out)
