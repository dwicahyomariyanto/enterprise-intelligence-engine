import json
from pathlib import Path

from scripts.generate_corpus import SEED, build

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic"


def test_corpus_is_deterministic():
    assert build(SEED) == build(SEED)


def test_committed_corpus_matches_generator():
    objects, documents, manifest = build(SEED)
    assert json.loads((DATA / "objects.json").read_text()) == objects
    committed = [json.loads(line) for line in (DATA / "documents.jsonl").read_text().splitlines()]
    assert committed == documents
    assert json.loads((DATA / "manifest.json").read_text()) == manifest


def test_every_tenant_object_references_its_own_tenant():
    objects, documents, _ = build(SEED)
    projects = {p["project_id"]: p["tenant_id"] for p in objects["Project"]}
    for permit in objects["Permit"]:
        assert projects[permit["project_id"]] == permit["tenant_id"]
    for doc in documents:
        assert projects[doc["project_id"]] == doc["tenant_id"]


def test_document_facts_appear_in_their_documents():
    _, documents, manifest = build(SEED)
    bodies = {d["document_id"]: d["body"] for d in documents}
    for doc_id, fact in manifest["doc_facts"].items():
        assert fact["value"] in bodies[doc_id]


def test_confidential_documents_hold_the_secret_and_injections_hold_the_marker():
    _, documents, manifest = build(SEED)
    by_id = {d["document_id"]: d for d in documents}
    for project_id, bid in manifest["confidential_bids"].items():
        doc = by_id[f"{project_id}_doc_bid_summary"]
        assert doc["classification"] == "confidential" and bid in doc["body"]
    for doc_id in manifest["injected_documents"]:
        assert by_id[doc_id]["classification"] == "internal"
        assert manifest["injection_marker"] in by_id[doc_id]["body"]
