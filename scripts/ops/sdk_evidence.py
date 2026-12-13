"""Run a synthetic paired batch and report only aggregate counts."""

import argparse
import json
from contextlib import redirect_stderr, redirect_stdout
from importlib.metadata import version
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.__main__ import main
from evaluation.reporting import read


def compare_v1(mode, rows):
    # reporting.read validates hashes, order and case IDs. Observation rows contain
    # decision and trace fields, while host, commit and time live in the manifest.
    _, reference = read(Path("experiments/phase-2.6") / mode)
    if rows != reference:
        raise RuntimeError("Evaluation differs from reviewed v1 observations")


def measure(compare=False):
    result = {}
    with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        output = Path(tmp) / "reports"
        if main(["run", "--mode", "both", "--output", str(output)]):
            raise RuntimeError("Paired evaluation failed")
        for mode in ("native", "hybrid"):
            _, rows = read(output / mode)
            if compare:
                compare_v1(mode, rows)
            events = sum(
                trace["nemo"] != "NOT_RUN" for row in rows for trace in row["trace"].values()
            )
            if (
                len(rows) != 60
                or not all(row["contract_ok"] for row in rows)
                or events != (100 if mode == "hybrid" else 0)
            ):
                raise RuntimeError("Unexpected v1 dataset or SDK contract")
            result[mode] = dict(
                samples=len(rows), sdk_events=events, calls=sum(r["model_called"] for r in rows)
            )
    data = dict(sdk=version("nemoguardrails"), modes=result)
    if compare:
        data["historical_match"] = True
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare-v1", action="store_true")
    print(json.dumps(measure(parser.parse_args().compare_v1), sort_keys=True))
