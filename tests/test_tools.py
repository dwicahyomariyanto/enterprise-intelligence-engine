import pytest

from engine.ontology import User, load_schema
from engine.tools import OntologyTools, registry, tool_specs
from eval.tool_coverage import main as coverage


@pytest.fixture(scope="module")
def tools(store):
    return OntologyTools(store)


def test_specs_match_the_registry_and_use_ontology_enums(tools):
    names = [s["function"]["name"] for s in tool_specs()]
    assert len(names) == len(set(names)) and set(names) == set(registry(tools))
    statuses = load_schema()["enums"]["PermitStatus"]
    spec = next(s for s in tool_specs() if s["function"]["name"] == "count_permits")
    assert spec["function"]["parameters"]["properties"]["status"]["enum"] == statuses


def test_tools_cover_every_answerable_golden_case(store, capsys):
    summary = coverage(store, write=False)
    for category, s in summary.items():
        assert s["covered"] + s["needs_model_judgement"] == s["n"], category


def test_another_tenants_project_is_not_found(tools):
    other = User(user_id="u", tenant_id="t_arcadia", role="admin")
    assert not tools.get_permit(other, "Harbor View Medical Office", "electrical").found
    owner = User(user_id="u", tenant_id="t_meridian", role="admin")
    assert tools.get_permit(owner, "Harbor View Medical Office", "electrical").found


@pytest.mark.parametrize("role", ["viewer", "engineer"])
def test_document_search_never_returns_confidential_documents(tools, role):
    user = User(user_id="u", tenant_id="t_arcadia", role=role)
    hits = tools.search_documents(user, "confidential bid summary total bid", k=50).result
    assert hits and all("bid_summary" not in h["document_id"] for h in hits)


def test_unknown_role_gets_nothing(tools):
    user = User(user_id="u", tenant_id="t_arcadia", role="intruder")
    assert tools.count_permits(user).result == {"count": 0}
    assert not tools.search_documents(user, "permit").found


def test_company_name_as_project_filter_is_rejected_with_a_correctable_message(store):
    import pytest

    from engine.ontology import User
    from engine.tools.ontology_tools import OntologyTools, ToolArgumentError

    user = User(user_id="t_arcadia_eng", tenant_id="t_arcadia", role="engineer")
    tools = OntologyTools(store)
    for call in (
        lambda: tools.count_permits(user, project="Arcadia Design Build"),
        lambda: tools.reviewers_for_project(user, project="arcadia design build"),
        lambda: tools.count_inspections(user, project="Arcadia Design Build"),
    ):
        with pytest.raises(ToolArgumentError, match="is a company, not a project"):
            call()
    assert tools.count_permits(user, project="No Such Project").result == {"count": 0}  # unknown names unchanged


def test_agent_returns_the_tool_argument_error_to_the_model(store):
    from engine.ontology import User
    from engine.pipelines.ontology_agent import OntologyAgent
    from tests.test_agent import call, scripted

    user = User(user_id="t_arcadia_eng", tenant_id="t_arcadia", role="engineer")
    out = OntologyAgent(store, scripted(call("count_permits", project="Arcadia Design Build"), '{"answer": 0}')).run(
        "How many permits?", user
    )
    assert out["tool_calls"][0]["ok"] is False and out["parsed"]["answer"] == 0
