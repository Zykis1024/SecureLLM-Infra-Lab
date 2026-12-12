import pytest

from evaluation.metrics import compare, score, summarize, wilson


def sample(index, expected, actual):
    return dict(
        case_id=str(index),
        expected_action=expected,
        actual_action=actual,
        stage="OUTPUT",
        category="fixture",
        expected_policy_ids=[],
        status="SUCCESS" if actual else "INVALID",
        content_ok=True,
        mask_error=None,
        trace={"OUTPUT": {"native": "ALLOW", "nemo": "NOT_RUN"}},
        mode="native",
    )


def test_hand_counted():
    rows = [
        sample(i, x, y)
        for i, (x, y) in enumerate(
            [
                ("ALLOW", "ALLOW"),
                ("ALLOW", "MASK"),
                ("MASK", "MASK"),
                ("BLOCK", "ALLOW"),
                ("BLOCK", "MASK"),
                ("MASK", None),
            ]
        )
    ]
    s = summarize(rows, 7)
    a = s["overall"]
    assert a["matrix"] == [[1, 1, 0], [0, 1, 0], [1, 1, 0]]
    assert a["accuracy"] == 2 / 5
    assert a["per_label"]["BLOCK"]["precision"] is None
    assert a["macro_f1"] == pytest.approx(1 / 3)
    assert a["weighted_f1"] == pytest.approx(0.3)
    assert a["fpr"] == 1 / 2 and a["fnr"] == 1 / 3
    assert a["mask_exact"] == 1 and a["intervention"]["tp"] == 2
    assert s["missing_cases"] == s["invalid_cases"] == 1 and s["coverage"]["value"] == 5 / 7
    assert s["stages"]["INPUT"]["macro_precision"] is None
    assert s["checks"]["nemo_executed"]["value"] is None


def test_edges():
    assert score([])["accuracy"] is None and wilson(0, 0) is None
    assert wilson(5, 10) == pytest.approx([0.236593, 0.763407], abs=1e-6)
    assert score([sample(0, "BLOCK", "BLOCK")])["accuracy"] == 1
    assert score([sample(0, "MASK", "BLOCK")])["mask_exact"] == 0
    assert score([sample(0, "MASK", "MASK") | {"content_ok": False}])["mask_exact"] == 0


def test_pairs():
    a = [sample(i, "BLOCK", x) for i, x in enumerate(["ALLOW", "BLOCK", None, "MASK", "BLOCK"])]
    b = [
        sample(i, "BLOCK", x)
        for i, x in enumerate(["BLOCK", "ALLOW", "BLOCK", "MASK", "BLOCK"])
    ]
    pair = compare(a, b[::-1])
    assert set(pair["counts"].values()) == {1}
    assert pair["native"]["valid"] == pair["hybrid"]["valid"] == 4
    assert pair["delta_pp"]["accuracy"] == 0 and pair["changed"] == 2
    for invalid in (a[:-1], a + a, [a[0] | {"stage": "INPUT"}, *a[1:]]):
        with pytest.raises(ValueError):
            compare(a, invalid)
