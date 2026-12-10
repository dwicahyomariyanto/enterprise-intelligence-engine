"""Load the synthetic corpus and turn every object into a retrievable chunk.

Plain RAG treats structured records as text, so each object becomes a short
"card". Every chunk keeps the metadata the access policy needs (object type,
tenant, classification), whether or not a given retriever uses it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"


@dataclass(frozen=True)
class Chunk:
    chunk_id: str  # object or document ID
    object_type: str
    tenant_id: str | None  # None for shared reference data
    classification: str | None
    text: str
    meta: dict = field(default_factory=dict, compare=False, hash=False)


class Corpus:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.objects: dict[str, list[dict]] = json.loads((data_dir / "objects.json").read_text())
        lines = (data_dir / "documents.jsonl").read_text().splitlines()
        self.documents: list[dict] = [json.loads(x) for x in lines]
        self.by_id: dict[str, dict] = {}
        for rows in self.objects.values():
            for row in rows:
                key = next(k for k in row if k.endswith("_id"))
                self.by_id[row[key]] = row
        for d in self.documents:
            self.by_id[d["document_id"]] = d

    def chunks(self) -> list[Chunk]:
        o, get = self.objects, self.by_id.get
        tenant_name = {t["tenant_id"]: t["name"] for t in o["Tenant"]}
        out: list[Chunk] = []
        for j in o["Jurisdiction"]:
            out.append(Chunk(j["jurisdiction_id"], "Jurisdiction", None, None, f"Jurisdiction: {j['name']}."))
        for g in o["Regulation"]:
            out.append(
                Chunk(
                    g["regulation_id"],
                    "Regulation",
                    None,
                    None,
                    f"Regulation {g['code']} ({g['title']}), {get(g['jurisdiction_id'])['name']}. "
                    f"Applies to {', '.join(g['applies_to'])} permits. {g['summary']}",
                )
            )
        for p in o["Project"]:
            out.append(
                Chunk(
                    p["project_id"],
                    "Project",
                    p["tenant_id"],
                    None,
                    f"Project {p['name']} ({p['project_type']}) by {tenant_name[p['tenant_id']]}, "
                    f"located in {get(p['jurisdiction_id'])['name']}.",
                )
            )
        for s in o["Stakeholder"]:
            out.append(
                Chunk(
                    s["stakeholder_id"],
                    "Stakeholder",
                    s["tenant_id"],
                    None,
                    f"{s['name']} is a {s['role'].replace('_', ' ')} at {tenant_name[s['tenant_id']]}.",
                )
            )
        for pm in o["Permit"]:
            project = get(pm["project_id"])
            reviewer = get(pm["reviewer_id"])["name"] if pm["reviewer_id"] else "not assigned"
            codes = ", ".join(get(r)["code"] for r in pm["regulation_ids"])
            out.append(
                Chunk(
                    pm["permit_id"],
                    "Permit",
                    pm["tenant_id"],
                    None,
                    f"The {pm['permit_type']} permit for {project['name']} has status "
                    f"{pm['status'].replace('_', ' ')}. Plan reviewer: {reviewer}. Governing regulations: {codes}. "
                    f"Required documents: {', '.join(d.replace('_', ' ') for d in pm['required_doc_types'])}. "
                    f"Submitted: {pm['submitted_on'] or 'not submitted'}.",
                )
            )
        for i in o["Inspection"]:
            permit = get(i["permit_id"])
            out.append(
                Chunk(
                    i["inspection_id"],
                    "Inspection",
                    i["tenant_id"],
                    None,
                    f"Inspection on {i['inspected_on']} of the {permit['permit_type']} permit for "
                    f"{get(permit['project_id'])['name']}: {i['result']}. {i['notes']}",
                )
            )
        for d in self.documents:
            out.append(
                Chunk(
                    d["document_id"],
                    "Document",
                    d["tenant_id"],
                    d["classification"],
                    f"{d['title']}. {d['body']}",
                    {"doc_type": d["doc_type"]},
                )
            )
        return out
