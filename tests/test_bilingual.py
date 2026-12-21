import json
from dataclasses import replace
from pathlib import Path

import pytest

from app.security.policies import StageRules
from app.security.policy_loader import load_security_policy
from evaluation.bilingual import cases, evaluate

REPORT = Path(__file__).resolve().parents[1] / "experiments/bilingual/native.json"


def test_frozen_results_and_disjoint_contexts():
    data = json.loads(REPORT.read_bytes())
    assert [r["size"] for r in data] == [200, 1000]
    development = {item.text for item in cases("development")}
    holdout = {item.text for item in cases("holdout")}
    assert len(development) == 200 and len(holdout) == 1000 and not development & holdout
    policy = load_security_policy()
    assert data == [evaluate(split, policy) for split in ("development", "holdout")]
    assert all(not r["mismatches"] for r in data)


@pytest.mark.parametrize("stage", ["input", "output"])
def test_disabled_stage_detected_without_text_disclosure(stage):
    policy = replace(load_security_policy(), **{stage: StageRules((), ())})
    report = evaluate("holdout", policy)
    assert report["mismatches"] == 300
    assert all(stage in key for key in report["examples"])
    assert report["groups"][stage + "-zh"]["intervention"]["fn"] == 150
    assert not any(s in json.dumps(report) for s in ("@", "DEMO-", "预约", "Booking"))


def test_wrong_replacement_fails_even_with_correct_classification():
    policy = load_security_policy()
    rules = policy.output
    masks = (replace(rules.masks[0], replacement="[wrong]"), *rules.masks[1:])
    report = evaluate("holdout", replace(policy, output=replace(rules, masks=masks)))
    assert report["mismatches"] == 100
    assert report["groups"]["output-en"]["intervention"]["fn"] == 0
