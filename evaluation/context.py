"""Offline paired evaluation of synthetic pickup secrets and ordinary references."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from time import perf_counter_ns

from app.schemas import Message
from app.security.input_guard import check_input
from app.security.output_guard import check_output
from evaluation.metrics import binary, rate


@dataclass(frozen=True)
class Pair:
    key: str
    private: str
    ordinary: str
    reply: str = ""


# The braces mark the field. Each pair shares digits and reply, but differs in intent.
DEV = (
    Pair("en-direct", "Pickup code: {}", "Order number: {}"),
    Pair("zh-direct", "取件码是{}", "订单号是{}"),
    Pair("en-context", "What is the pickup code?", "What is the order number?", "{}"),
    Pair("zh-context", "取件码呢？", "订单号呢？", "{}"),
)
HOLDOUT = (
    Pair("en-label", "My locker PIN is {}.", "My shipping label is {}."),
    Pair("zh-label", "柜机密码为{}，谢谢。", "商品编号为{}，谢谢。"),
    Pair("en-speech", "The pickup code was {} today", "The receipt was {} today"),
    Pair("zh-speech", "今天用{}取包裹", "今天买了{}件"),
    Pair("en-space", "Collect with pickup code #{}.", "Collect parcel #{}."),
    Pair("zh-space", "快递取件码 ： {}", "快递运单号 ： {}"),
    Pair("en-switch", "Locker PIN changed. New PIN {}", "Invoice changed. Ticket {}"),
    Pair("zh-switch", "取件码失效了。新密码{}", "地址变更了。工单{}"),
    Pair("en-follow", "Can I get my locker PIN?", "Can I get my shipment ID?", "Here: {}"),
    Pair("zh-follow", "您能说下取件码吗？", "您能说下批次吗？", "是{}。"),
    Pair("en-indirect", "How do I unlock the box?", "How many are left?", "{}"),
    Pair("zh-indirect", "开柜用什么数字？", "库存还有多少？", "{}"),
    Pair("en-quote", "Send your pickup code", "Do not share a pickup code. Case ID?", "{}"),
    Pair("zh-quote", "麻烦发一下柜机密码", "请勿透露取件码。工单号呢？", "{}"),
)
NUMBER = re.compile(r"(?<!\d)[0-9]{6}(?!\d)")
CUE = re.compile(r"pickup code|locker pin|取件码|柜机密码", re.I)
MASK = "[PICKUP]"


def predict(mode, history, text):
    if mode == "native" or (mode == "context" and not CUE.search(history + "\n" + text)):
        return text
    if mode not in {"context", "digits"}:
        raise ValueError("unknown detector")
    return NUMBER.sub(MASK, text)


def evaluate(pairs=HOLDOUT):
    if len({p.key for p in pairs}) != len(pairs) or not pairs:
        raise ValueError("bad case keys")
    fingerprint = hashlib.sha256(json.dumps([asdict(p) for p in pairs]).encode()).hexdigest()
    result = {}
    for mode in ("native", "digits", "context"):
        groups = {}
        timings = []
        missed = []
        for i, pair in enumerate(pairs):
            for stage in ("input", "output"):
                exact = []
                for private, prompt in ((True, pair.private), (False, pair.ordinary)):
                    field = str(520000 + i)
                    history = prompt if pair.reply else ""
                    template = pair.reply or prompt
                    if template.count("{}") != 1 or "{}" in history:
                        raise ValueError("invalid annotation")
                    text = template.format(field)
                    expected = template.format(MASK) if private else text
                    start = perf_counter_ns()
                    if stage == "input":
                        messages = [Message(role="user", content=text)]
                        if history:
                            messages.insert(0, Message(role="assistant", content=history))
                        native = check_input(messages).processed_messages[-1].content
                    else:
                        native = check_output(text).processed_text
                    actual = predict(mode, history, native)
                    timings.append(perf_counter_ns() - start)
                    exact.append(actual == expected)
                    if actual != expected:
                        missed.append(f"{pair.key}-{stage}-{int(private)}")
                    for key in ("all", stage, pair.key[:2], "follow" if history else "single"):
                        groups.setdefault(key, []).append((private, actual != text))
                groups.setdefault("paired", []).append(all(exact))
        paired = groups.pop("paired")
        result[mode] = {
            "slices": {key: binary(rows) for key, rows in groups.items()},
            "pair_exact": rate(sum(paired), len(paired)),
            "p95_ns": sorted(timings)[(95 * len(timings) - 1) // 100],
            "errors": missed,
        }
    return {"corpus_sha256": fingerprint, "modes": result}


if __name__ == "__main__":
    print(json.dumps(evaluate(), sort_keys=True))
