import os

import pytest

from engine.store import Store
from engine.store.db import connect


@pytest.fixture(scope="session")
def store():
    """A freshly built test database (eie_test). Skipped without PostgreSQL unless REQUIRE_DB=1."""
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
