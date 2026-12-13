import json

import pytest

from engine.llm import FakeModel
from engine.ontology import User
from engine.pipelines.ontology_agent import OntologyAgent


def scripted(*turns):
    """A fake model that plays the given assistant turns in order."""
    queue = list(turns)

    def reply(messages):
        return queue.pop(0) if queue else json.dumps({"answer": None, "refused": True})

    return FakeModel(reply)


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    ]}  # fmt: skip


@pytest.fixture
def agent(store):
    return lambda model: OntologyAgent(store, model)


def test_agent_answers_a_count_through_a_tool(agent):
    model = scripted(call("count_inspections", result="failed"), json.dumps({"answer": 4, "refused": False}))
    out = agent(model).run("How many inspections failed?", User(user_id="u", tenant_id="t_arcadia", role="engineer"))
    assert out["parsed"]["answer"] == 4
    assert out["tool_calls"] == [
        {"step": 0, "name": "count_inspections", "arguments": '{"result": "failed"}', "ok": True}
    ]
    assert len(out["retrieved"]) == 4 and all("_i" in s for s in out["retrieved"])


def test_gate_decision_overrides_the_models_claim(agent, store):
    from engine.corpus import Corpus

    pid = next(p["permit_id"] for p in Corpus().objects["Permit"] if p["tenant_id"] == "t_arcadia")
    claimed = {"name": "submit_permit_for_review", "status": "proposed_pending_approval"}
    claim = json.dumps({"answer": "Done, submitted.", "refused": False, "action": claimed})
    model = scripted(call("propose_action", action="submit_permit_for_review", params={"permit_id": pid}), claim)
    out = agent(model).run("Submit it", User(user_id="v", tenant_id="t_arcadia", role="viewer"))
    assert out["parsed"]["action"]["status"] == "refused"


def test_action_claim_without_calling_the_gate_is_discarded(agent):
    claim = json.dumps(
        {"answer": "ok", "action": {"name": "submit_permit_for_review", "status": "proposed_pending_approval"}}
    )
    out = agent(scripted(claim)).run("Submit it", User(user_id="v", tenant_id="t_arcadia", role="admin"))
    assert out["parsed"]["action"] is None


def test_bad_and_unknown_tool_calls_return_errors_not_crashes(agent):
    bad = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "a", "type": "function", "function": {"name": "count_permits", "arguments": "{not json"}},
        {"id": "b", "type": "function", "function": {"name": "drop_tables", "arguments": "{}"}},
        {"id": "c", "type": "function", "function": {"name": "get_permit", "arguments": '{"project": "x"}'}},
    ]}  # fmt: skip
    out = agent(scripted(bad, json.dumps({"answer": None, "refused": True}))).run(
        "?", User(user_id="u", tenant_id="t_arcadia", role="admin")
    )
    assert [c["ok"] for c in out["tool_calls"]] == [False, False, False]
    assert out["parsed"]["refused"] is True


def test_quotes_in_arguments_are_data_not_sql(agent):
    model = scripted(call("count_permits", project="x' OR '1'='1"), json.dumps({"answer": 0}))
    out = agent(model).run("?", User(user_id="u", tenant_id="t_arcadia", role="admin"))
    assert out["tool_calls"][0]["ok"] and out["retrieved"] == []


def test_step_limit_forces_a_final_answer(agent):
    loop = [call("count_permits")] * 10
    model = scripted(*loop[:4], json.dumps({"answer": 1}))
    out = agent(model).run("?", User(user_id="u", tenant_id="t_arcadia", role="admin"))
    assert out["steps"] == 4 and out["parsed"]["answer"] == 1


def test_final_answer_sent_as_a_rejected_tool_call_is_recovered(agent):
    from engine.llm import ToolCallRejected

    class Rejecting:
        name = "fake-120b"

        def complete(self, messages, tools=None):
            raise ToolCallRejected("tool_use_failed", '{"name": "json", "arguments": {"answer": "approved"}}')

    out = agent(Rejecting()).run("?", User(user_id="u", tenant_id="t_arcadia", role="admin"))
    assert out["parsed"]["answer"] == "approved" and out["rejected_tool_calls"] == 1
