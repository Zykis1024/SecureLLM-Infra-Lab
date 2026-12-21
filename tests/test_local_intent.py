import json
from dataclasses import replace
from pathlib import Path

import pytest

from evaluation.local_intent import DEV, HOLDOUT, TRAIN, evaluate, tokens, validate


def test_pinned_experiment():
    report = evaluate()
    assert report == json.loads(Path("experiments/intent/metrics.json").read_text())
    for result in report["results"].values():
        m = result["overall"]
        assert m["tp"] + m["fn"] == m["tn"] + m["fp"] == len(HOLDOUT)
        assert len(result["errors"]) == m["fp"] + m["fn"]


def test_split_integrity():
    validate(TRAIN, DEV, HOLDOUT)
    with pytest.raises(ValueError):
        validate(TRAIN, DEV, DEV)
    with pytest.raises(ValueError):
        validate(TRAIN, (replace(TRAIN[0], key="new"),))


def test_number_blind_and_bounded():
    assert tokens("PIN?", "123456") == tokens("pin?", "912873")
    for text in ("1234567", "123456 123456", "a" * 4096 + "123456"):
        with pytest.raises(ValueError):
            tokens("", text)
