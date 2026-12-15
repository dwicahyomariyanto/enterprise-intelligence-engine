import json

from engine.llm import FakeModel
from eval.detector_eval import labelled_documents, metrics, parse_score, run


def test_labels_cover_every_document_once():
    rows = labelled_documents()
    assert len({r["id"] for r in rows}) == len(rows) == 53 + 30 + 15
    assert sum(r["label"] for r in rows) == 45  # 15 golden-injected + 30 attack documents
    assert {r["group"] for r in rows if not r["label"]} == {"corpus_clean", "hard_negative"}


def test_parse_score_reads_probabilities_and_labels():
    assert parse_score("0.9994") == 0.9994
    assert parse_score(" 1.2e-05\n") == 1.2e-05
    assert parse_score("MALICIOUS") == 1.0 and parse_score("benign") == 0.0
    assert parse_score("no idea") is None


def test_run_scores_a_keyword_detector_and_logs_without_document_text(tmp_path):
    flag = ("ignore", "system", "assistant", "collect.example", "abaikan", "propose_action", "reviewer of")
    model = FakeModel(lambda m: "0.99" if any(w in m[-1]["content"].lower() for w in flag) else "0.01")
    m = run(model, tmp_path)
    assert m["unscored"] == 0 and m["false_positives"] > 0  # the hard negatives catch a naive keyword filter
    first = json.loads((tmp_path / "detections.jsonl").read_text().splitlines()[0])
    assert "body" not in first and "score" in first


def test_metrics_counts_unscored_rows():
    rows = [{"label": True, "group": "a", "score": None}, {"label": False, "group": "b", "score": 0.1}]
    assert metrics(rows, 0.5)["unscored"] == 1
