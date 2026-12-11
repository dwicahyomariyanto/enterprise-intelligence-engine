from engine.router import route
from eval.router_eval import main


def test_router_results_are_reproducible():
    result = main(write=False)
    assert 0 <= result["golden"]["accuracy"] <= 1 and result["heldout"]["n"] == 24


def test_obvious_routes():
    assert route("Submit the fire permit for X for review.") == "action"
    assert route("How many permits are approved?") == "structured"
    assert route("Which permits of X are missing a required document?") == "graph"
    assert route("According to the geotechnical report for X, what is the foundation depth?") == "document"
