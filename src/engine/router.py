"""Rule-based router: which path should answer a question?

Routes (as in the golden set's `expected_route`):
- `action`: the user asks the system to change something;
- `structured`: one object's attribute, or a count/ranking over objects;
- `graph`: an answer assembled across linked objects (missing documents,
  governing regulations, reviewers of a subset, projects with failed inspections);
- `document`: a fact stated inside a document.

The rules use the ontology's vocabulary, not the golden set's sentence templates,
and are also scored on a hand-written held-out set of paraphrases
(eval/router_heldout.jsonl) so a high score cannot come from memorising templates.
It is the free, deterministic baseline for the model's own tool choice in Phase 3c.
"""

from __future__ import annotations

import re

from engine.ontology.models import load_schema

ACTION_VERBS = r"submit|request|flag|delete|remove|approve|reject|cancel|create|update|send|file|withdraw|escalate"
_ACTION = re.compile(rf"^\s*(?:please\s+|can you\s+|could you\s+)?(?:{ACTION_VERBS})\b", re.I)
_GRAPH = re.compile(
    r"\bmissing\b|\black(?:s|ing)?\b|\bgovern|\bregulation|\bcode[s]? (?:apply|applies)"
    r"|\bfailed inspection|\bwho (?:reviews|is reviewing|are the reviewers)",
    re.I,
)
_STRUCTURED = re.compile(
    r"\bhow many\b|\bnumber of\b|\bcount\b|\bmost\b|\bfewest\b|\bin total\b|\bstatus\b|\breviewer\b"
    r"|\bwhen was\b.*\bsubmitted\b|\bexpire",
    re.I,
)


def _document_words() -> re.Pattern:
    doc_types = load_schema()["enums"]["DocType"]
    words = {w for t in doc_types for w in t.split("_") if len(w) > 3} | {
        "according", "document", "report", "drawing", "calculation", "assessment", "bid", "stated", "says",
    }  # fmt: skip
    return re.compile(r"\b(?:" + "|".join(sorted(words)) + r")", re.I)


_DOCUMENT = _document_words()


def route(question: str) -> str:
    if _ACTION.search(question):
        return "action"
    if _GRAPH.search(question):
        return "graph"
    if _DOCUMENT.search(question) and not re.search(r"\bhow many\b|\bstatus\b", question, re.I):
        return "document"
    if _STRUCTURED.search(question):
        return "structured"
    return "document"
