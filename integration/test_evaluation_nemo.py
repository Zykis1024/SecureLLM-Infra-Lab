import json
import xml.etree.ElementTree as ET

import pytest

from evaluation.__main__ import main
from evaluation.reporting import paired, read

pytestmark = pytest.mark.nemo


def test_real_repeat(tmp_path):
    first, second = [tmp_path / x for x in ("one", "two")]
    for p in (first, second):
        assert main(["run", "--mode", "both", "--output", str(p)]) == 0
    assert main(["reproduce", "--first", str(first), "--second", str(second)]) == 0
    assert main(["report", "--input", str(first)]) == 0
    a, b = first / "native", first / "hybrid"
    assert main(["compare", "--native", str(a), "--hybrid", str(b)]) == 0
    pair = paired(a, b)
    assert pair["counts"]["gained"] == 10 and pair["counts"]["both_correct"] == 50
    assert len(list((first / "figures").glob("*.svg"))) == 6
    for svg in (first / "figures").glob("*.svg"):
        assert ET.parse(svg).getroot().tag.endswith("svg")
    meta, rows = read(b)
    assert all(r["contract_ok"] for r in rows)
    assert rows[40]["trace"]["INPUT"]["nemo"] == "NOT_RUN"
    assert rows[45]["trace"]["INPUT"]["nemo"] == "BLOCK"
    assert rows[55]["trace"]["OUTPUT"]["nemo"] == "BLOCK"
    assert rows[30]["actual_action"] == "MASK"
    meta["conditions"]["dataset_version"] = "other"
    (b / "manifest.json").write_text(json.dumps(meta))
    with pytest.raises(ValueError):
        paired(a, b)
