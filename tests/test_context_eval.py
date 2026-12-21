import json

import pytest

from evaluation.context import DEV, HOLDOUT, Pair, evaluate, predict


def test_disjoint_pairs():
    assert not {p.key for p in DEV} & {p.key for p in HOLDOUT}
    assert evaluate(DEV)["modes"]["context"]["pair_exact"]["value"] == 1
    assert evaluate(DEV)["corpus_sha256"] != evaluate()["corpus_sha256"]


def test_label_controls():
    report = evaluate()
    assert "520000" not in json.dumps(report)
    modes = report["modes"]
    assert modes["digits"]["slices"]["all"]["fp"] == 28
    assert modes["native"]["slices"]["all"]["fn"] == 28
    assert modes["context"]["slices"]["all"]["fp"] == 4
    assert modes["context"]["slices"]["all"]["fn"] == 6
    assert modes["context"]["pair_exact"]["n"] == 18
    for mode in modes.values():
        assert mode["slices"]["input"] == mode["slices"]["output"]


def test_bad_cases():
    with pytest.raises(ValueError):
        evaluate(DEV * 2)
    with pytest.raises(ValueError):
        evaluate([Pair("en", "missing", "{}")])
    with pytest.raises(ValueError):
        predict("other", "", "123456")
