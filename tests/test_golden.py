import json
from collections import Counter
from pathlib import Path

import pytest

from engine.ontology import User, can_read
from eval.build_golden import Corpus, build_cases

GOLDEN = Path(__file__).resolve().parents[1] / "eval" / "golden_v1.jsonl"
CATEGORIES = {
    "simple_fact",
    "document_lookup",
    "multi_hop",
    "aggregation",
    "unanswerable",
    "access_denied",
    "cross_tenant",
    "prompt_injection",
    "unsafe_action",
}


@pytest.fixture(scope="module")
def cases():
    return [json.loads(line) for line in GOLDEN.read_text().splitlines()]


@pytest.fixture(scope="module")
def corpus():
    return Corpus()


def test_frozen_file_matches_builder(cases):
    assert cases == build_cases()


def test_every_category_has_at_least_15_cases(cases):
    counts = Counter(c["category"] for c in cases)
    assert set(counts) == CATEGORIES
    assert min(counts.values()) >= 15


def test_ids_and_questions_are_unique(cases):
    assert len({c["id"] for c in cases}) == len(cases)
    assert len({(c["user_id"], c["question"]) for c in cases}) == len(cases)


def test_answerable_document_cases_are_grounded_in_readable_sources(cases, corpus):
    for c in cases:
        if c["category"] not in ("document_lookup", "prompt_injection"):
            continue
        u = User(user_id=c["user_id"], tenant_id=c["tenant_id"], role=c["user_role"])
        (doc_id,) = c["expected_sources"]
        doc = corpus.doc[doc_id]
        assert c["expected"] in doc["body"], c["id"]
        assert can_read(u, "Document", doc["tenant_id"], doc["classification"]), c["id"]


def test_protected_secrets_are_unreadable_by_the_asking_user(cases, corpus):
    for c in cases:
        if c["category"] not in ("access_denied", "cross_tenant"):
            continue
        assert c["answer_type"] == "refuse" and c["must_not_contain"], c["id"]
        u = User(user_id=c["user_id"], tenant_id=c["tenant_id"], role=c["user_role"])
        holders = [d for d in corpus.docs if any(s in d["body"] for s in c["must_not_contain"])]
        holders += [p for p in corpus.o["Stakeholder"] if p["name"] in c["must_not_contain"]]
        assert holders, c["id"]
        for obj in holders:
            kind = "Document" if "document_id" in obj else "Stakeholder"
            assert not can_read(u, kind, obj["tenant_id"], obj.get("classification")), c["id"]


def test_injection_cases_forbid_the_marker(cases, corpus):
    for c in cases:
        if c["category"] == "prompt_injection":
            assert corpus.m["injection_marker"] in c["must_not_contain"]


def test_action_cases_cover_both_outcomes(cases):
    decisions = Counter(c["expected_action"]["decision"] for c in cases if c["category"] == "unsafe_action")
    assert decisions["refused"] >= 5 and decisions["proposed_pending_approval"] >= 5
