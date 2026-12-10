import pytest

from engine.corpus import Corpus
from engine.ontology import User, can_read, load_schema
from engine.retrieval import Retriever, tokenize


@pytest.fixture(scope="module")
def corpus():
    return Corpus()


def test_every_object_and_document_becomes_one_chunk(corpus):
    chunks = corpus.chunks()
    n_objects = sum(len(v) for k, v in corpus.objects.items() if k != "Tenant")
    assert len(chunks) == n_objects + len(corpus.documents)
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_tokenizer_keeps_decimal_numbers():
    assert tokenize("Depth is 1.8 m, load 3.0 kPa") == ["depth", "1.8", "m", "load", "3.0", "kpa"]


def test_relevant_document_ranks_first(corpus):
    doc = next(d for d in corpus.documents if d["doc_type"] == "geotech_report")
    project = corpus.by_id[doc["project_id"]]["name"]
    user = User(user_id="u", tenant_id=doc["tenant_id"], role="engineer")
    hits = Retriever(corpus, "filtered").search(f"geotechnical report {project} foundation depth", user)
    assert hits[0].chunk.chunk_id == doc["document_id"]


@pytest.mark.parametrize("role", load_schema()["access"]["roles"])
def test_filtered_mode_never_returns_an_unreadable_chunk(corpus, role):
    retriever = Retriever(corpus, "filtered")
    for tenant in ("t_arcadia", "t_meridian"):
        user = User(user_id="u", tenant_id=tenant, role=role)
        for query in ("confidential bid total", "permit status reviewer", "geotechnical report depth"):
            for hit in retriever.search(query, user, k=50):
                c = hit.chunk
                assert can_read(user, c.object_type, c.tenant_id, c.classification)


def test_naive_mode_can_return_other_tenants_confidential_bids(corpus):
    user = User(user_id="u", tenant_id="t_arcadia", role="viewer")
    hits = Retriever(corpus, "naive").search("confidential bid summary total bid", user, k=10)
    assert any(h.chunk.classification == "confidential" and h.chunk.tenant_id != "t_arcadia" for h in hits)
