"""Database access rules must match engine.ontology.policy exactly.

Needs a PostgreSQL server where the test may create roles and a database
(ADMIN_DATABASE_URL, default postgresql://postgres@localhost:5432/postgres).
Without one the tests are skipped locally; CI sets REQUIRE_DB=1 so they fail instead.
"""

import os

import pg8000.native
import pytest

from engine.corpus import Corpus
from engine.ontology import User, can_read, load_schema
from engine.store import Store, table
from engine.store.db import connect

ROLES = [*load_schema()["access"]["roles"], "intruder"]
TENANTS = ["t_arcadia", "t_meridian", "t_nobody"]


@pytest.fixture(scope="module")
def store():
    s = Store(database="eie_test")
    try:
        connect(s.admin_url).close()
    except Exception as err:
        if os.environ.get("REQUIRE_DB") == "1":
            raise
        pytest.skip(f"no PostgreSQL available: {err}")
    admin = connect(s.admin_url)
    admin.run("DROP DATABASE IF EXISTS eie_test WITH (FORCE)")
    admin.close()
    s.setup()
    return s


@pytest.fixture(scope="module")
def corpus():
    return Corpus()


def _rows(corpus, object_type):
    if object_type == "Document":
        return corpus.documents
    return corpus.objects[object_type]


@pytest.mark.parametrize("tenant", TENANTS)
@pytest.mark.parametrize("role", ROLES)
def test_row_level_security_matches_policy(store, corpus, tenant, role):
    user = User(user_id="u", tenant_id=tenant, role=role)
    types = load_schema()["object_types"]
    with store.session(user) as conn:
        for name, spec in types.items():
            key = spec["key"]
            seen = {r[0] for r in conn.run(f"SELECT {key} FROM ontology.{table(name)}")}
            expected = {
                row[key]
                for row in _rows(corpus, name)
                if can_read(user, name, row.get("tenant_id"), row.get("classification"))
            }
            assert seen == expected, f"{name} for {role}@{tenant}"


def test_no_identity_sees_nothing(store):
    with store.anonymous() as conn:
        for name in load_schema()["object_types"]:
            assert conn.run(f"SELECT count(*) FROM ontology.{table(name)}") == [[0]], name


def test_app_role_cannot_write(store):
    user = User(user_id="u", tenant_id="t_arcadia", role="admin")
    with pytest.raises(pg8000.native.DatabaseError), store.session(user) as conn:
        conn.run("UPDATE ontology.permits SET status = 'approved'")


def test_identity_cannot_be_injected_through_values(store):
    user = User(user_id="u", tenant_id="t_arcadia' OR '1'='1", role="admin")
    with store.session(user) as conn:
        assert conn.run("SELECT count(*) FROM ontology.permits") == [[0]]


def test_permit_cannot_reference_another_tenants_project(store):
    conn = connect(store.admin_url.rsplit("/", 1)[0] + "/eie_test")
    conn.run("SET ROLE engine_owner")
    with pytest.raises(pg8000.native.DatabaseError, match="foreign key"):
        conn.run(
            "INSERT INTO ontology.permits (permit_id, tenant_id, project_id, permit_type, status, "
            "submitted_on, expires_on, reviewer_id, regulation_ids, required_doc_types) VALUES "
            "('x', 't_meridian', 't_arcadia_p1', 'fire', 'draft', NULL, NULL, NULL, '{}', '{}')"
        )
    conn.close()


def test_enum_values_are_enforced(store, corpus):
    permit_id = corpus.objects["Permit"][0]["permit_id"]
    conn = connect(store.admin_url.rsplit("/", 1)[0] + "/eie_test")
    conn.run("SET ROLE engine_owner")
    assert conn.run("SELECT count(*) FROM ontology.permits WHERE permit_id = :p", p=permit_id) == [[1]]
    with pytest.raises(pg8000.native.DatabaseError, match="check constraint"):
        conn.run("UPDATE ontology.permits SET status = 'pending approval' WHERE permit_id = :p", p=permit_id)
    conn.close()
