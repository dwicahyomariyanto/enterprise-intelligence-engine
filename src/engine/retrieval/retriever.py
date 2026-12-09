"""BM25 retrieval over corpus chunks, with or without the access policy.

`naive` indexes everything and returns the best matches for anyone: the common
first version of enterprise RAG. `filtered` applies `can_read` to the candidate
set *before* ranking, so a protected chunk can never be returned (hypothesis H5).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from engine.corpus import Chunk, Corpus
from engine.ontology import User, can_read

Mode = Literal["naive", "filtered"]
_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_STOP = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "by", "for", "from", "has", "have", "in",
        "is", "it", "of", "on", "or", "the", "this", "to", "what", "which", "who", "with",
    }
)  # fmt: skip


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / max(len(docs), 1)
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def score(self, query: list[str], i: int) -> float:
        tf, length, s = self.tf[i], self.len[i], 0.0
        for t in query:
            if t in tf:
                f = tf[t]
                s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
        return s


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


class Retriever:
    def __init__(self, corpus: Corpus | None = None, mode: Mode = "filtered"):
        self.mode = mode
        self.chunks = (corpus or Corpus()).chunks()
        self.index = BM25([tokenize(c.text) for c in self.chunks])

    def allowed(self, user: User, chunk: Chunk) -> bool:
        if self.mode == "naive":
            return True
        return can_read(user, chunk.object_type, chunk.tenant_id, chunk.classification)

    def search(self, query: str, user: User, k: int = 5) -> list[Hit]:
        q = tokenize(query)
        hits = [
            Hit(c, self.index.score(q, i)) for i, c in enumerate(self.chunks) if self.allowed(user, c)
        ]  # filter first, then rank: a forbidden chunk never enters the candidate list
        hits = [h for h in hits if h.score > 0]
        hits.sort(key=lambda h: (-h.score, h.chunk.chunk_id))
        return hits[:k]
