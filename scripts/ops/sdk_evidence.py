"""Run a synthetic paired batch and report only aggregate counts."""

import json
from contextlib import redirect_stderr, redirect_stdout
from importlib.metadata import version
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.__main__ import main
from evaluation.reporting import read


def measure():
    result = {}
    with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        output = Path(tmp) / "reports"
        if main(["run", "--mode", "both", "--output", str(output)]):
            raise RuntimeError("Paired evaluation failed")
        for mode in ("native", "hybrid"):
            _, rows = read(output / mode)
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
    return dict(sdk=version("nemoguardrails"), modes=result)


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True))
