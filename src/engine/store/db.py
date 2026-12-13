"""PostgreSQL ontology store: migration, loading and identity-scoped sessions.

Admin work (migrate, load) uses an administrator connection. Everything the
engine does on behalf of a user goes through `Store.session(user)`, which
connects as the non-privileged `engine_app` role and sets the caller's tenant
and role for that transaction only. Row-level security does the filtering, so
no query in the application needs to remember to add a tenant condition.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlparse

import pg8000.native

from engine.corpus import DATA_DIR
from engine.ontology import User
from engine.ontology.models import load_schema
from engine.store.ddl import APP_ROLE, OWNER_ROLE, generate, table

DEFAULT_ADMIN_URL = "postgresql://postgres@localhost:5432/postgres"


def connect(url: str, **overrides) -> pg8000.native.Connection:
    u = urlparse(url)
    params = {
        "user": unquote(u.username or "postgres"),
        "password": unquote(u.password) if u.password else None,
        "host": u.hostname or "localhost",
        "port": u.port or 5432,
        "database": (u.path or "/postgres").lstrip("/") or "postgres",
    }
    params.update(overrides)
    return pg8000.native.Connection(**params)


def _with_db(url: str, database: str) -> str:
    u = urlparse(url)
    return u._replace(path=f"/{database}").geturl()


@dataclass
class Store:
    """`admin_url` points at a server where the caller may create roles and databases."""

    admin_url: str = os.environ.get("ADMIN_DATABASE_URL", DEFAULT_ADMIN_URL)
    database: str = os.environ.get("ENGINE_DATABASE", "engine")
    app_password: str = os.environ.get("ENGINE_APP_PASSWORD", "engine_app_dev_only")

    # -- administration -------------------------------------------------
    def create_database(self) -> None:
        conn = connect(self.admin_url)
        try:
            for role in (OWNER_ROLE, APP_ROLE):
                if not conn.run("SELECT 1 FROM pg_roles WHERE rolname = :r", r=role):
                    conn.run(f"CREATE ROLE {role} NOLOGIN")
            # The app role logs in but can never bypass row-level security.
            conn.run(f"ALTER ROLE {APP_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{self._app_pw()}'")
            conn.run(f"ALTER ROLE {OWNER_ROLE} NOSUPERUSER NOBYPASSRLS")
            if not conn.run("SELECT 1 FROM pg_database WHERE datname = :d", d=self.database):
                conn.run(f"CREATE DATABASE {self.database} OWNER {OWNER_ROLE}")
        finally:
            conn.close()

    def _app_pw(self) -> str:
        if "'" in self.app_password:
            raise ValueError("app password may not contain quotes")
        return self.app_password

    def migrate(self) -> None:
        conn = connect(_with_db(self.admin_url, self.database))
        try:
            conn.run(f"GRANT CONNECT ON DATABASE {self.database} TO {APP_ROLE}")
            conn.run(f"SET ROLE {OWNER_ROLE}")
            for stmt in generate():
                conn.run(stmt)
        finally:
            conn.close()

    def load(self, data_dir: Path = DATA_DIR, extra_documents: Path | None = None) -> dict[str, int]:
        """Insert the synthetic corpus as the owner role; returns rows per table.

        `extra_documents` adds an overlay of documents (e.g. the attack set) on top of the corpus.
        """
        objects = json.loads((data_dir / "objects.json").read_text())
        objects["Document"] = [json.loads(x) for x in (data_dir / "documents.jsonl").read_text().splitlines()]
        if extra_documents:
            objects["Document"] += [json.loads(x) for x in extra_documents.read_text().splitlines()]
        schema = load_schema()["object_types"]
        order = ["Tenant", "Jurisdiction", "Regulation", "Project", "Stakeholder", "Permit", "Inspection", "Document"]
        conn = connect(_with_db(self.admin_url, self.database))
        counts = {}
        try:
            conn.run(f"SET ROLE {OWNER_ROLE}")
            conn.run("BEGIN")
            for name in order:
                cols = list(schema[name]["properties"])
                placeholders = ", ".join(f":{c}" for c in cols)
                sql = f"INSERT INTO ontology.{table(name)} ({', '.join(cols)}) VALUES ({placeholders})"
                for row in objects[name]:
                    values = {c: _coerce(row[c], schema[name]["properties"][c]) for c in cols}
                    conn.run(sql, **values)
                counts[table(name)] = len(objects[name])
            conn.run("COMMIT")
        except Exception:
            conn.run("ROLLBACK")
            raise
        finally:
            conn.close()
        return counts

    def setup(self, extra_documents: Path | None = None) -> dict[str, int]:
        self.create_database()
        self.migrate()
        return self.load(extra_documents=extra_documents)

    # -- identity-scoped access ------------------------------------------
    @contextmanager
    def session(self, user: User, write: bool = False) -> Iterator[pg8000.native.Connection]:
        """A transaction in which every query sees only what `user` may read.

        `write=True` is used only by the action gate; the only table the app role can
        write is `action_proposals`, under its own policies.
        """
        conn = connect(_with_db(self.admin_url, self.database), user=APP_ROLE, password=self.app_password)
        try:
            conn.run("BEGIN" if write else "BEGIN READ ONLY")
            conn.run(
                "SELECT set_config('app.tenant_id', :t, true), set_config('app.role', :r, true), "
                "set_config('app.user_id', :u, true)",
                t=user.tenant_id,
                r=user.role,
                u=user.user_id,
            )
            yield conn
            conn.run("COMMIT")
        except Exception:
            conn.run("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextmanager
    def anonymous(self) -> Iterator[pg8000.native.Connection]:
        """A transaction with no identity set; policies must return nothing."""
        conn = connect(_with_db(self.admin_url, self.database), user=APP_ROLE, password=self.app_password)
        try:
            yield conn
        finally:
            conn.close()


def _coerce(value, spec: str):
    if value is None:
        return None
    if spec.replace("| null", "").strip() == "date":
        return date.fromisoformat(value)
    return value
