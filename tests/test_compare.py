from eval.compare import paired_diff, verdicts


def test_paired_difference_and_interval():
    diff, lo, hi = paired_diff([0, 0, 1, 1], [1, 1, 1, 1])
    assert diff == 0.5 and lo <= diff <= hi


def test_h1_requires_15_points_and_an_interval_above_zero():
    good = {
        "multi_hop": {"diff": 0.3, "ci95": [0.1, 0.5]},
        "simple_fact": {"diff": 0.0},
        "document_lookup": {"diff": 0},
    }
    weak = {"multi_hop": {"diff": 0.2, "ci95": [-0.05, 0.4]}, "simple_fact": {"diff": -0.05}}
    v = verdicts(good, weak)
    assert v["all"]["H1_multi_hop_gain_ge_15pts_ci_excludes_0"] and v["all"]["H2_no_drop_over_2pts_on_simple"]
    assert not v["heldout"]["H1_multi_hop_gain_ge_15pts_ci_excludes_0"]
    assert not v["heldout"]["H2_no_drop_over_2pts_on_simple"]
