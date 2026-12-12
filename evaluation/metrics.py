"""Experiment A. All rates use [0, 1]. Keep counts for independent recomputation."""

from collections import Counter
from math import sqrt

from evaluation.dataset import STAGES

LABELS = ("ALLOW", "MASK", "BLOCK")
KEYS = ("accuracy", "macro_precision", "macro_recall", "macro_f1", "fpr", "fnr", "mask_exact")


def ratio(n: int, d: int) -> float | None:
    return n / d if d else None


def wilson(n: int, d: int) -> list[float] | None:
    if not d:
        return None
    z = 1.959963984540054
    p = n / d
    mid = n + z * z / 2
    margin = z * sqrt(n * (1 - p) + z * z / 4)
    return [max(0, (mid - margin) / (d + z * z)), min(1, (mid + margin) / (d + z * z))]


def rate(n: int, d: int) -> dict:
    return dict(n=n, d=d, value=ratio(n, d), wilson95=wilson(n, d))


def binary(pairs: list[tuple[bool, bool]]) -> dict:
    table = Counter(pairs)
    tp, fp, tn, fn = [
        table[k] for k in ((True, True), (False, True), (False, False), (True, False))
    ]
    return dict(
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        support=tp + fn,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fp + fn),
        fpr=ratio(fp, fp + tn),
        fnr=ratio(fn, tp + fn),
        specificity=ratio(tn, tn + fp),
    )


def score(rows: list[dict]) -> dict:
    pairs = [
        (r["expected_action"], r["actual_action"]) for r in rows if r["status"] == "SUCCESS"
    ]
    counts = Counter(pairs)
    if any(x not in LABELS or y not in LABELS for x, y in pairs):
        raise ValueError("unknown decision")
    cm = [[counts[x, y] for y in LABELS] for x in LABELS]
    per = {k: binary([(x == k, y == k) for x, y in pairs]) for k in LABELS}
    intervention = binary([(x != "ALLOW", y != "ALLOW") for x, y in pairs])
    correct = sum(counts[x, x] for x in LABELS)
    averages = {}
    for key in ("precision", "recall", "f1"):
        defined = [v for v in per.values() if v[key] is not None]
        averages["macro_" + key] = ratio(sum(v[key] for v in defined), len(defined))
        averages["weighted_" + key] = ratio(
            sum(v[key] * v["support"] for v in defined), sum(v["support"] for v in defined)
        )
    masks = [r for r in rows if r["status"] == "SUCCESS" and r["expected_action"] == "MASK"]
    hits = [r for r in masks if r["actual_action"] == "MASK"]
    exact = sum(bool(r["content_ok"]) for r in hits)
    return dict(
        labels=LABELS,
        matrix=cm,
        valid=len(pairs),
        invalid=len(rows) - len(pairs),
        correct=correct,
        incorrect=len(pairs) - correct,
        accuracy=ratio(correct, len(pairs)),
        accuracy_counts=rate(correct, len(pairs)),
        per_label=per,
        intervention=intervention,
        fpr=intervention["fpr"],
        fnr=intervention["fnr"],
        **averages,
        mask_hit_counts=rate(len(hits), len(masks)),
        mask_exact_counts=rate(exact, len(masks)),
        mask_exact=ratio(exact, len(masks)),
        mask_errors=Counter(r["mask_error"] for r in masks if r["mask_error"]),
    )


def summarize(rows: list[dict], planned: int) -> dict:
    overall = score(rows)
    if len(rows) > planned or len({r["case_id"] for r in rows}) != len(rows):
        raise ValueError("inconsistent case count")
    checks = {}
    for key in (
        "contract_ok",
        "action_ok",
        "http_ok",
        "model_ok",
        "policy_ok",
        "content_ok",
        "stage_ok",
        "short_circuit_ok",
        "request_linked",
        "audit_valid",
    ):
        selected = [r for r in rows if r.get(key) is not None]
        checks[key] = rate(sum(r[key] for r in selected), len(selected))
    for engine in ("native", "nemo"):
        stages = [
            r["trace"][r["stage"]]
            for r in rows
            if r["status"] == "SUCCESS"
            and (
                engine == "native"
                or (r["mode"] == "hybrid" and r["trace"][r["stage"]]["native"] != "BLOCK")
            )
        ]
        checks[engine + "_executed"] = rate(
            sum(t[engine] != "NOT_RUN" for t in stages), len(stages)
        )
    return dict(
        planned_cases=planned,
        executed_cases=len(rows),
        missing_cases=planned - len(rows),
        valid_cases=overall["valid"],
        invalid_cases=overall["invalid"],
        coverage=rate(overall["valid"], planned),
        errors_by_type=Counter(r["status"] for r in rows if r["status"] != "SUCCESS"),
        overall=overall,
        checks=checks,
        stages={s: score([r for r in rows if r["stage"] == s]) for s in STAGES},
    )


def compare(left: list[dict], right: list[dict]) -> dict:
    """Pair by ID. Invalid pairs never contribute to either paired score."""
    a, b = ({r["case_id"]: r for r in rows} for rows in (left, right))
    if len(a) != len(left) or len(b) != len(right) or a.keys() != b.keys():
        raise ValueError("unpaired dataset")
    paired = [[], []]
    changes = []
    counts = dict(both_correct=0, gained=0, lost=0, both_wrong=0, invalid=0)
    for k, x in a.items():
        y = b[k]
        if any(
            x[t] != y[t]
            for t in ("stage", "category", "expected_action", "expected_policy_ids")
        ):
            raise ValueError("labels differ")
        outcome = "invalid"
        if x["status"] == y["status"] == "SUCCESS":
            paired[0].append(x)
            paired[1].append(y)
            truth = x["expected_action"]
            outcome = (("both_wrong", "gained"), ("lost", "both_correct"))[
                x["actual_action"] == truth
            ][y["actual_action"] == truth]
        counts[outcome] += 1
        changes.append(
            dict(
                case_id=k,
                stage=x["stage"],
                expected=x["expected_action"],
                native=x["actual_action"],
                hybrid=y["actual_action"],
                outcome=outcome,
            )
        )
    lscore, rscore = map(score, paired)
    delta = {
        k: None if None in (lscore[k], rscore[k]) else round(100 * (rscore[k] - lscore[k]), 10)
        for k in KEYS
    }
    changed = sum(
        x["actual_action"] != y["actual_action"] for x, y in zip(*paired, strict=True)
    )
    return dict(
        counts=counts,
        changes=changes,
        delta_pp=delta,
        changed=changed,
        unchanged=len(paired[0]) - changed,
        net=counts["gained"] - counts["lost"],
        native=lscore,
        hybrid=rscore,
    )
