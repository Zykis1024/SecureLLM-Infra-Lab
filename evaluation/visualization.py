"""Small deterministic SVG figures. All labels come from fixed vocabulary."""

from html import escape
from pathlib import Path

from evaluation.metrics import KEYS

NATIVE = "#21629c"
HYBRID = "#007562"
TITLES = (
    "Accuracy",
    "Macro precision",
    "Macro recall",
    "Macro F1",
    "False positive rate",
    "False negative rate",
    "Exact masking",
)


def pct(x: float | None) -> str:
    return "N/A" if x is None else f"{x:.2%}"


class Figure:
    def __init__(self, title: str, note: str, height: int):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 {height}" role="img">',
            f"<title>{escape(title)}</title>",
            '<rect width="100%" height="100%" rx="14" fill="#f5f8fc"/>',
        ]
        self.text(34, 43, title, 25)
        self.text(34, 72, note, 16, color="#46617c")

    def text(self, x, y, label, size=17, anchor="start", color="#102f49"):
        self.parts.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'font-family="sans-serif" text-anchor="{anchor}">{escape(str(label))}</text>'
        )

    def rect(self, x, y, w, h, color):
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{color}"/>'
        )

    def save(self, path: Path):
        path.write_text("\n".join([*self.parts, "</svg>", ""]), encoding="utf8")


def bars(path, title, note, labels, values, legend, scale=1, percent=True):
    f = Figure(title, note, 160 + len(labels) * 76)
    for i, name in enumerate(legend):
        f.rect(232 + i * 200, 92, 16, 16, (NATIVE, HYBRID)[i])
        f.text(255 + i * 200, 106, name)
    for j, label in enumerate(labels):
        y = 130 + j * 76
        f.text(34, y + 21, label)
        for i, v in enumerate(values[j]):
            top = y + 26 * i
            f.rect(232, top, 440, 19, "#dfe7f0")
            if v:
                f.rect(232, top, 440 * v / scale, 19, (NATIVE, HYBRID)[i])
            f.text(760, top + 16, pct(v) if percent else v, 17, "end")
    f.save(path)


def figures(folder: Path, rows: list[dict], pair: dict):
    folder.mkdir(exist_ok=True)
    names = ["benign", "synthetic_sensitive", "synthetic_policy_conflict"]
    totals = [
        [
            sum(r["stage"] == s and r["category"] == name for r in rows)
            for s in ("INPUT", "OUTPUT")
        ]
        for name in names
    ]
    bars(
        folder / "distribution.svg",
        "Cases by target stage",
        f"Unique cases · n = {len(rows)}",
        ["Ordinary", "Synthetic fields", "Teaching markers"],
        totals,
        ["Input", "Output"],
        max(map(max, totals)),
        False,
    )
    scores = [pair["native"], pair["hybrid"]]
    maximum = max(1, *(max(row) for s in scores for row in s["matrix"]))
    for mode, s in zip(("native", "hybrid"), scores, strict=True):
        f = Figure(
            mode.title() + " decisions",
            f"Rows expected · Columns observed · n = {s['valid']} · Scale 0–{maximum}",
            425,
        )
        for i, name in enumerate(s["labels"]):
            f.text(303 + 175 * i, 117, name, 17, "middle")
            f.text(34, 180 + i * 90, name)
            for j, value in enumerate(s["matrix"][i]):
                intensity = value / maximum
                shade = int(235 - 165 * intensity)
                f.rect(
                    220 + j * 175,
                    132 + i * 90,
                    166,
                    82,
                    f"rgb({shade - 20},{shade},{shade + 20})",
                )
                f.text(
                    303 + j * 175,
                    183 + i * 90,
                    value,
                    26,
                    "middle",
                    "#fff" if intensity > 0.5 else "#132e40",
                )
        f.save(folder / f"{mode}.svg")
    bars(
        folder / "metrics.svg",
        "Paired classification metrics",
        f"0–100% · {scores[0]['valid']} pairs · Last two rows use intervention vs allow",
        TITLES[:-1],
        [[s[k] for s in scores] for k in KEYS[:-1]],
        ["Native", "Hybrid"],
    )
    bars(
        folder / "masking.svg",
        "Masking accuracy",
        f"0–100% · Expected MASK · n = {scores[0]['mask_exact_counts']['d']}",
        ["Action match", "Exact content"],
        [[s[k + "_counts"]["value"] for s in scores] for k in ("mask_hit", "mask_exact")],
        ["Native", "Hybrid"],
    )
    bars(
        folder / "pairs.svg",
        "Paired outcomes",
        "Count by common action label · One pair per case",
        ["Both correct", "Hybrid gain", "Hybrid loss", "Both wrong", "Invalid"],
        [
            [pair["counts"][k]]
            for k in ("both_correct", "gained", "lost", "both_wrong", "invalid")
        ],
        [f"Cases (0–{len(rows)})"],
        len(rows),
        False,
    )
