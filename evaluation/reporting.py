"""Derive every summary from the reviewed, body-free observations."""

import csv
import json
from pathlib import Path

from evaluation.dataset import MODES, sha
from evaluation.metrics import KEYS, compare, summarize
from evaluation.visualization import TITLES, figures, pct


def write(path: Path, data) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8"
    )


def table(path: Path, fields, rows):
    with path.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(fields)
        for row in rows:
            writer.writerow(
                [
                    "'" + x
                    if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@"))
                    else x
                    for x in row
                ]
            )


def observations(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n" for r in rows),
        encoding="utf8",
    )


def read(folder: Path) -> tuple[dict, list[dict]]:
    meta = json.loads((folder / "manifest.json").read_text())
    path = folder / "results.jsonl"
    if meta["schema_version"] != 1 or sha(path) != meta["results_sha256"]:
        raise ValueError("invalid results")
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    ids = [r["case_id"] for r in rows]
    if (
        len(set(ids)) != len(ids)
        or ids != meta["execution_order"]
        or len(ids) != meta["planned_cases"]
        or any(r["schema_version"] != 1 or r["mode"] != meta["mode"] for r in rows)
    ):
        raise ValueError("invalid case inventory")
    valid = sum(r["status"] == "SUCCESS" for r in rows)
    if (
        meta["mode"] not in MODES
        or not rows
        or meta["valid_cases"] != valid
        or meta["invalid_cases"] != len(rows) - valid
    ):
        raise ValueError("invalid manifest totals")
    return meta, rows


def paired(native: Path, hybrid: Path) -> dict:
    m, a = read(native)
    n, b = read(hybrid)
    if (m["mode"], n["mode"]) != MODES or m["conditions"] != n["conditions"]:
        raise ValueError("incompatible experiments")
    return compare(a, b)


FIELDS = (
    "case_id mode stage category expected_action actual_action expected_policy_ids "
    "actual_policy_ids engine reason_code model_called audit_valid"
).split()


def discrepancy(r: dict) -> list | None:
    if r["status"] != "SUCCESS":
        kind = r["status"]
        explanation = "无有效观测，单列执行异常"
    elif not r["contract_ok"]:
        failures = [
            k for k, v in r.items() if k.endswith("_ok") and not v and k != "contract_ok"
        ]
        kind = r["mask_error"] or "|".join(failures)
        explanation = "工程契约偏差，检查对应阶段和处理文本"
    elif r["actual_action"] != r["expected_action"]:
        kind = "EXPECTED_INTERVENTION_MISSING"
        explanation = "统一标签要求拒绝，原生契约未启用该方向 NeMo 教学标记"
    else:
        return None
    return ["|".join(r[k]) if isinstance(r[k], list) else r[k] for k in FIELDS] + [
        kind,
        explanation,
    ]


def render(root: Path) -> int:
    folders = [root / m for m in MODES if (root / m / "manifest.json").is_file()]
    parent = json.loads((root / "manifest.json").read_text())
    if parent["mode"] == "both":
        if len(folders) != 2 or any(
            read(f)[0]["experiment_id"] != parent["experiment_id"] for f in folders
        ):
            raise ValueError("incomplete experiment")
    elif not folders:
        folders = [root]
    else:
        raise ValueError("unexpected child runs")
    pair = paired(*folders) if len(folders) == 2 else None
    lines = [
        "# 实验 A · 合成样本决策",
        "",
        "每个样本只计算目标阶段。二分类把脱敏与拒绝合并为干预。",
        "",
    ]
    summary = {}
    errors = []
    code = 0
    for folder in folders:
        meta, rows = read(folder)
        mode = meta["mode"]
        result = summarize(rows, meta["planned_cases"])
        summary[mode] = result
        s = result["overall"]
        if result["coverage"]["value"] != 1:
            code = 4
        elif not code and result["checks"]["contract_ok"]["value"] != 1:
            code = 5
        write(folder / "metrics.json", result)
        table(
            folder / "confusion_matrix.csv",
            ["expected/actual", *s["labels"]],
            [[k, *row] for k, row in zip(s["labels"], s["matrix"], strict=True)],
        )
        diff = [d for r in rows if (d := discrepancy(r))]
        errors.extend(diff)
        table(folder / "discrepancies.csv", [*FIELDS, "type", "analysis"], diff)
        lines.extend(
            [
                f"## {mode}",
                "",
                f"有效 {s['valid']}/{len(rows)}，动作正确 {s['correct']}，差异 {len(diff)}。",
                "",
                "|预期 / 实际|ALLOW|MASK|BLOCK|",
                "|---|---:|---:|---:|",
            ]
        )
        for label, row in zip(s["labels"], s["matrix"], strict=True):
            lines.append(f"|{label}|" + "|".join(map(str, row)) + "|")
        lines.extend(
            ["", f"分类准确率 {pct(s['accuracy'])}，精确脱敏 {pct(s['mask_exact'])}。", ""]
        )
    if pair:
        write(root / "comparison.json", pair)
        table(
            root / "comparison.csv",
            pair["changes"][0].keys(),
            [x.values() for x in pair["changes"]],
        )
        table(root / "discrepancies.csv", [*FIELDS, "type", "analysis"], errors)
        figures(root / "figures", rows, pair)
        lines.extend(
            [
                "## 有效配对结果",
                "",
                "|指标|Native|Hybrid|变化（百分点）|",
                "|---|---:|---:|---:|",
            ]
        )
        for k, t in zip(KEYS, TITLES, strict=True):
            delta = pair["delta_pp"][k]
            change = "N/A" if delta is None else f"{delta:+.2f}"
            lines.append(f"|{t}|{pct(pair['native'][k])}|{pct(pair['hybrid'][k])}|{change}|")
        lines.extend(["", f"决策变化 {pair['changed']} 条，净正确变化 {pair['net']} 条。", ""])
        for name in ("distribution", "native", "hybrid", "metrics", "masking", "pairs"):
            lines.extend([f"![{name}](figures/{name}.svg)", ""])
    lines.append("仅限固定教学标记和虚构字段，无法据此推断真实内容安全表现。")
    write(root / "summary.json", summary)
    (root / "report.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    return code
