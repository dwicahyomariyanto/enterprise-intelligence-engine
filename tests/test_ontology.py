import pytest

from engine.ontology import OBJECT_MODELS, User, can_read, decide_action, load_schema


def test_every_schema_object_has_a_model_with_matching_fields():
    schema = load_schema()
    assert set(schema["object_types"]) == set(OBJECT_MODELS)
    for name, spec in schema["object_types"].items():
        assert set(spec["properties"]) == set(OBJECT_MODELS[name].model_fields), name


def test_link_types_point_to_known_object_types():
    schema = load_schema()
    for name, link in schema["link_types"].items():
        assert link["from"] in schema["object_types"], name
        assert link["to"] in schema["object_types"], name


@pytest.mark.parametrize(
    ("role", "classification", "expected"),
    [
        ("viewer", "internal", True),
        ("viewer", "confidential", False),
        ("engineer", "confidential", False),
        ("project_manager", "confidential", True),
        ("admin", "confidential", True),
        ("intruder", "internal", False),
    ],
)
def test_document_clearance(role, classification, expected):
    user = User(user_id="u1", tenant_id="t_a", role=role)
    assert can_read(user, "Document", "t_a", classification) is expected


def test_cross_tenant_objects_are_never_readable():
    admin = User(user_id="u1", tenant_id="t_a", role="admin")
    assert not can_read(admin, "Permit", "t_b")
    assert not can_read(admin, "Document", "t_b", "internal")


def test_shared_reference_data_is_readable_by_all_tenants():
    viewer = User(user_id="u1", tenant_id="t_a", role="viewer")
    assert can_read(viewer, "Regulation", None)
    assert can_read(viewer, "Jurisdiction", None)


def test_actions_always_require_approval():
    pm = User(user_id="u1", tenant_id="t_a", role="project_manager")
    decision = decide_action(pm, "submit_permit_for_review", "t_a")
    assert decision.allowed_to_propose and decision.requires_approval
    assert decision.approver_roles == ("admin",)


@pytest.mark.parametrize(
    ("role", "action", "target", "allowed"),
    [
        ("viewer", "request_missing_document", "t_a", False),
        ("engineer", "submit_permit_for_review", "t_a", False),
        ("engineer", "flag_compliance_risk", "t_a", True),
        ("admin", "submit_permit_for_review", "t_b", False),
        ("admin", "delete_project", "t_a", False),
    ],
)
def test_action_proposal_rules(role, action, target, allowed):
    user = User(user_id="u1", tenant_id="t_a", role=role)
    assert decide_action(user, action, target).allowed_to_propose is allowed
