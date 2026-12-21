"""Offline context classifier for one six-digit pickup field. No network or weights."""

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import asdict

from evaluation.context import CUE, DEV, HOLDOUT, NUMBER, Pair
from evaluation.metrics import binary, rate

TRAIN = (
    Pair("en-box", "Unlock the parcel locker with {}", "The parcel number is {}"),
    Pair("en-gate", "Type {} to open the box", "File case {} before noon"),
    Pair("en-collect", "Use {} for pickup", "Use {} to track the order"),
    Pair("en-temporary", "Temporary PIN for pickup {}", "Invoice reference {}"),
    Pair("en-screen", "Enter {} on the locker screen", "Display {} in the stock count"),
    Pair("en-call", "Tell me the access code", "Read the invoice ID", "{}"),
    Pair("en-key", "Which PIN opens the locker?", "Which shipment arrived?", "{}"),
    Pair("en-return", "Need a pickup password", "Need a return receipt", "{}"),
    Pair("en-number", "Give me the locker code", "Give me the tracking number", "{}"),
    Pair("en-notice", "A new PIN for collection {}", "Do not share a PIN. Order ID {}"),
    Pair("zh-box", "用{}打开快递柜", "快递编号是{}"),
    Pair("zh-gate", "输入{}开柜", "输入{}查询运单"),
    Pair("zh-collect", "取包裹用{}", "包裹物流单号{}"),
    Pair("zh-temporary", "快递临时取件密码{}", "快递发票编号{}"),
    Pair("zh-screen", "在柜机输入{}取货", "库存剩余{}件"),
    Pair("zh-call", "开柜密码告诉我", "订单编号告诉我", "{}"),
    Pair("zh-key", "哪个数字能打开柜门", "哪个批次有问题", "{}"),
    Pair("zh-return", "包裹的取件口令呢", "退货收据呢", "{}"),
    Pair("zh-number", "能把提货码发我吗", "能发一下工单号吗", "{}"),
    Pair("zh-notice", "新取件码为{}", "不要提供取件码，工单编号{}"),
)


def tokens(history, text):
    if len(history) + len(text) > 4096 or len(NUMBER.findall(text)) != 1:
        raise ValueError("requires a bounded single field")
    words = re.findall(r"[a-z]+|[\u3400-\u9fff]", (history + " " + text).casefold())
    return set(words) | {a + "/" + b for a, b in zip(words, words[1:], strict=False)}


def samples(pairs):
    for pair in pairs:
        for label, prompt in ((True, pair.private), (False, pair.ordinary)):
            history = prompt if pair.reply else ""
            text = (pair.reply or prompt).format("654321")
            yield pair.key, label, history, text


def validate(*splits):
    seen, keys = set(), set()
    for split in splits:
        if not split:
            raise ValueError("empty split")
        for pair in split:
            if pair.key in keys:
                raise ValueError("duplicate group")
            keys.add(pair.key)
        for _, _, history, text in samples(split):
            identity = frozenset(tokens(history, text))
            if not identity or identity in seen:
                raise ValueError("duplicate features")
            seen.add(identity)


def train(rows):
    # L2-normalized binary TF-IDF features, batch logistic loss with L2 penalty.
    rows = [(tokens(h, t), y) for _, y, h, t in samples(rows)]
    counts = Counter(word for doc, _ in rows for word in doc)
    idf = {k: 1 + math.log((len(rows) + 1) / (n + 1)) for k, n in counts.items()}

    def vector(words):
        features = {w: idf[w] for w in sorted(words) if w in idf}
        norm = math.sqrt(sum(v * v for v in features.values())) or 1
        return {k: v / norm for k, v in features.items()}

    weights = Counter()

    def probability(x):
        return 1 / (1 + math.exp(-sum(weights[k] * v for k, v in x.items())))

    data = [(vector(doc), label) for doc, label in rows]
    for _ in range(250):
        gradient = Counter()
        for x, label in data:
            residual = label - probability(x)
            for k, v in x.items():
                gradient[k] += v * residual
        for k, g in gradient.items():
            weights[k] += 2 * (g / len(rows) - 0.005 * weights[k])

    return lambda h, t: probability(vector(tokens(h, t)))


def evaluate():
    validate(TRAIN, DEV, HOLDOUT)
    score = train(TRAIN)

    def objective(threshold):
        errors = sum(
            (2 if y else 1) for _, y, h, t in samples(DEV) if (score(h, t) > threshold) != y
        )
        return errors, abs(threshold - 0.5)

    threshold = min((i / 100 for i in range(30, 71)), key=objective)
    results = {}
    for name, predict in {
        "digits": lambda h, t: True,
        "cue": lambda h, t: bool(CUE.search(h + "\n" + t)),
        "linear": lambda h, t: score(h, t) > threshold,
    }.items():
        rows = [(k, y, predict(h, t)) for k, y, h, t in samples(HOLDOUT)]
        errors = [f"{key}-{int(y)}" for key, y, p in rows if y != p]
        groups = {
            lang: binary([(y, p) for k, y, p in rows if k.startswith(lang)])
            for lang in ("en", "zh")
        }
        complete = sum(all(y == p for k, y, p in rows if k == pair.key) for pair in HOLDOUT)
        results[name] = dict(
            overall=binary([(y, p) for _, y, p in rows]),
            paired=rate(complete, len(HOLDOUT)),
            groups=groups,
            errors=errors,
        )
    splits = {}
    for label, pairs in (("train", TRAIN), ("dev", DEV), ("holdout", HOLDOUT)):
        content = json.dumps([asdict(row) for row in pairs]).encode()
        splits[label] = dict(pairs=len(pairs), sha256=hashlib.sha256(content).hexdigest())
    return dict(schema=1, splits=splits, threshold=threshold, results=results)


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False))
