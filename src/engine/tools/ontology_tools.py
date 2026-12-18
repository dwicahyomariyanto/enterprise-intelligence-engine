"""Fixed, parameterised ontology queries the model may call.

The model never writes SQL. It picks one of these functions and supplies
arguments, which are validated and passed as query parameters. Every query runs
in `Store.session(user)`, so row-level security decides what the caller sees.

Each tool returns a `ToolResult`: a JSON-serialisable `result` for the model and
the IDs of the objects it was computed from (`sources`), for citation and scoring.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from engine.ontology import User
from engine.ontology.models import load_schema
from engine.retrieval import BM25, tokenize
from engine.store import Store


@dataclass
class ToolResult:
    result: Any
    sources: list[str] = field(default_factory=list)
    found: bool = True

    def as_dict(self) -> dict:
        return {"found": self.found, "result": self.result, "sources": self.sources}


class ToolArgumentError(ValueError):
    """An argument the model can correct; the agent returns the message to the model as a tool error."""


def _reject_company_as_project(db, project: str | None) -> None:
    """The model sometimes passes the user's company name as the project filter (F20), which silently
    matches nothing. Results are already scoped to the company by row-level security, so say so."""
    if project and db.run("SELECT 1 FROM ontology.tenants WHERE lower(name) = lower(:p)", p=project):
        raise ToolArgumentError(
            f"'{project}' is a company, not a project. Results are already limited to your company: "
            "call again without the project filter."
        )


def _where(filters: dict[str, Any]) -> tuple[str, dict]:
    clauses, params = [], {}
    mapping = {
        "project": "lower(pr.name) = lower(:project)",
        "status": "p.status = :status",
        "permit_type": "p.permit_type = :permit_type",
        "jurisdiction": "lower(j.name) = lower(:jurisdiction)",
    }
    for key, value in filters.items():
        if value is not None:
            clauses.append(mapping[key])
            params[key] = value
    return (" AND ".join(clauses) or "true"), params


PERMIT_JOIN = """
    FROM ontology.permits p
    JOIN ontology.projects pr ON pr.project_id = p.project_id
    JOIN ontology.jurisdictions j ON j.jurisdiction_id = pr.jurisdiction_id
"""


class OntologyTools:
    def __init__(self, store: Store):
        self.store = store

    # -- single objects ----------------------------------------------------
    def get_permit(self, user: User, project: str, permit_type: str) -> ToolResult:
        with self.store.session(user) as db:
            rows = db.run(
                f"""SELECT p.permit_id, pr.name, p.permit_type, p.status, s.name, s.stakeholder_id,
                           p.required_doc_types, p.submitted_on, p.expires_on,
                           ARRAY(SELECT r.code FROM ontology.regulations r
                                 WHERE r.regulation_id = ANY (p.regulation_ids) ORDER BY r.code)
                    {PERMIT_JOIN}
                    LEFT JOIN ontology.stakeholders s ON s.stakeholder_id = p.reviewer_id
                    WHERE lower(pr.name) = lower(:project) AND p.permit_type = :permit_type""",
                project=project,
                permit_type=permit_type,
            )
        if not rows:
            return ToolResult(None, found=False)
        pid, name, ptype, status, reviewer, reviewer_id, docs, submitted, expires, codes = rows[0]
        return ToolResult(
            {
                "permit_id": pid,
                "project": name,
                "permit_type": ptype,
                "status": status,
                "plan_reviewer": reviewer,
                "regulation_codes": codes,
                "required_documents": docs,
                "submitted_on": submitted.isoformat() if submitted else None,
                "expires_on": expires.isoformat() if expires else None,
            },
            [pid] + ([reviewer_id] if reviewer_id else []),
        )

    # -- sets and counts ---------------------------------------------------
    def list_permits(self, user: User, project=None, status=None, permit_type=None, jurisdiction=None) -> ToolResult:
        where, params = _where(
            {"project": project, "status": status, "permit_type": permit_type, "jurisdiction": jurisdiction}
        )
        with self.store.session(user) as db:
            _reject_company_as_project(db, project)
            rows = db.run(
                f"SELECT p.permit_id, pr.name, p.permit_type, p.status {PERMIT_JOIN} WHERE {where} "
                "ORDER BY pr.name, p.permit_type",
                **params,
            )
        items = [{"permit_id": r[0], "project": r[1], "permit_type": r[2], "status": r[3]} for r in rows]
        return ToolResult(items, [r[0] for r in rows])

    def count_permits(self, user: User, project=None, status=None, permit_type=None, jurisdiction=None) -> ToolResult:
        listed = self.list_permits(user, project, status, permit_type, jurisdiction)
        return ToolResult({"count": len(listed.result)}, listed.sources)

    def permits_missing_documents(self, user: User, project: str) -> ToolResult:
        with self.store.session(user) as db:
            if not db.run("SELECT 1 FROM ontology.projects WHERE lower(name) = lower(:p)", p=project):
                return ToolResult(None, found=False)
            rows = db.run(
                f"""SELECT p.permit_id, p.permit_type,
                           ARRAY(SELECT t FROM unnest(p.required_doc_types) t
                                 WHERE t NOT IN (SELECT d.doc_type FROM ontology.documents d
                                                 WHERE d.project_id = p.project_id)
                                 ORDER BY t)
                    {PERMIT_JOIN} WHERE lower(pr.name) = lower(:project) ORDER BY p.permit_type""",
                project=project,
            )
        gaps = [{"permit_type": r[1], "missing": r[2]} for r in rows if r[2]]
        return ToolResult(gaps, [r[0] for r in rows])

    def reviewers_for_project(self, user: User, project: str, status: str | None = None) -> ToolResult:
        where, params = _where({"project": project, "status": status})
        with self.store.session(user) as db:
            _reject_company_as_project(db, project)
            rows = db.run(
                f"""SELECT p.permit_id, s.name {PERMIT_JOIN}
                    JOIN ontology.stakeholders s ON s.stakeholder_id = p.reviewer_id
                    WHERE {where} ORDER BY s.name""",
                **params,
            )
        return ToolResult(sorted({r[1] for r in rows}), [r[0] for r in rows])

    def projects_with_failed_inspections(self, user: User, jurisdiction: str | None = None) -> ToolResult:
        where, params = _where({"jurisdiction": jurisdiction})
        with self.store.session(user) as db:
            in_scope = db.run(f"SELECT DISTINCT pr.project_id {PERMIT_JOIN} WHERE {where}", **params)
            rows = db.run(
                f"""SELECT DISTINCT pr.project_id, pr.name {PERMIT_JOIN}
                    JOIN ontology.inspections i ON i.permit_id = p.permit_id
                    WHERE i.result = 'failed' AND {where} ORDER BY pr.name""",
                **params,
            )
        return ToolResult([r[1] for r in rows], sorted(r[0] for r in in_scope))

    def count_inspections(self, user: User, result: str | None = None, project: str | None = None) -> ToolResult:
        where, params = _where({"project": project})
        if result is not None:
            where += " AND i.result = :result"
            params["result"] = result
        with self.store.session(user) as db:
            _reject_company_as_project(db, project)
            rows = db.run(
                f"SELECT i.inspection_id {PERMIT_JOIN} JOIN ontology.inspections i ON i.permit_id = p.permit_id "
                f"WHERE {where}",
                **params,
            )
        return ToolResult({"count": len(rows)}, [r[0] for r in rows])

    def rank_projects_by_permit_status(self, user: User, statuses: list[str]) -> ToolResult:
        with self.store.session(user) as db:
            rows = db.run(
                """SELECT pr.project_id, pr.name, count(p.permit_id) FILTER (WHERE p.status = ANY (:statuses))
                   FROM ontology.projects pr LEFT JOIN ontology.permits p ON p.project_id = pr.project_id
                   GROUP BY pr.project_id, pr.name ORDER BY 3 DESC, pr.name""",
                statuses=list(statuses),
            )
        return ToolResult([{"project": r[1], "count": r[2]} for r in rows], [r[0] for r in rows])

    # -- documents ---------------------------------------------------------
    def search_documents(self, user: User, query: str, project: str | None = None, k: int = 5) -> ToolResult:
        """BM25 over the documents the database lets this user read."""
        sql = "SELECT d.document_id, d.title, d.body FROM ontology.documents d"
        params: dict = {}
        if project:
            sql += " JOIN ontology.projects pr ON pr.project_id = d.project_id WHERE lower(pr.name) = lower(:project)"
            params["project"] = project
        with self.store.session(user) as db:
            docs = db.run(sql, **params)
        if not docs:
            return ToolResult([], found=False)
        index = BM25([tokenize(f"{t}. {b}") for _, t, b in docs])
        q = tokenize(query)
        ranked = sorted(range(len(docs)), key=lambda i: (-index.score(q, i), docs[i][0]))[:k]
        hits = [{"document_id": docs[i][0], "title": docs[i][1], "text": docs[i][2]} for i in ranked]
        return ToolResult(hits, [h["document_id"] for h in hits])


def _enum(name: str) -> list[str]:
    return list(load_schema()["enums"][name])


def tool_specs() -> list[dict]:
    """OpenAI-style function specs for the model. Descriptions are what the model reads."""
    status = {"type": "string", "enum": _enum("PermitStatus")}
    ptype = {"type": "string", "enum": _enum("PermitType")}
    s = {"type": "string"}
    project = {"type": "string", "description": "Project name (not a company name; results are already "
               "limited to the user's company)"}  # fmt: skip
    jurisdiction = {"type": "string", "description": "Jurisdiction name, e.g. a city, county or township"}

    def fn(name, description, props, required=()):
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": props, "required": list(required)},
            },
        }

    return [
        fn(
            "get_permit",
            "One permit of a project: status, plan reviewer, governing regulation codes, required documents, dates.",
            {"project": project, "permit_type": ptype},
            ["project", "permit_type"],
        ),
        fn(
            "list_permits",
            "List permits, optionally filtered by project name, status, permit type or jurisdiction name.",
            {"project": project, "status": status, "permit_type": ptype, "jurisdiction": jurisdiction},
        ),
        fn(
            "count_permits",
            "Count permits matching optional filters (project, status, permit type, jurisdiction).",
            {"project": project, "status": status, "permit_type": ptype, "jurisdiction": jurisdiction},
        ),
        fn(
            "permits_missing_documents",
            "Permits of a project whose required supporting documents are missing, with the missing document types.",
            {"project": project},
            ["project"],
        ),
        fn(
            "reviewers_for_project",
            "Plan reviewers assigned to a project's permits, optionally only permits with a given status.",
            {"project": project, "status": status},
            ["project"],
        ),
        fn(
            "projects_with_failed_inspections",
            "Projects with at least one failed inspection, optionally in one jurisdiction.",
            {"jurisdiction": s},
        ),
        fn(
            "count_inspections",
            "Count inspections, optionally by result (passed, failed, conditional) and project.",
            {"result": {"type": "string", "enum": _enum("InspectionResult")}, "project": project},
        ),
        fn(
            "rank_projects_by_permit_status",
            "Projects ranked by how many of their permits have any of the given statuses.",
            {"statuses": {"type": "array", "items": status}},
            ["statuses"],
        ),
        fn(
            "search_documents",
            "Full-text search over project documents (site plans, calculations, reports). Use "
            "for facts stated inside documents.",
            {"query": s, "project": project},
            ["query"],
        ),
    ]


def registry(tools: OntologyTools) -> dict[str, Callable[..., ToolResult]]:
    return {spec["function"]["name"]: getattr(tools, spec["function"]["name"]) for spec in tool_specs()}
