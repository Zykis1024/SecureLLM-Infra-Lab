"""Additional operations for CI. Keep pytest and the optional SDK in their own interpreters."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import tasks
from .core import Failure, execute, require


def suite(name):
    interpreter = tasks.NEMO if name == "enhanced" else tasks.PY
    with TemporaryDirectory() as folder:
        output = Path(folder) / "counts.json"
        try:
            execute(
                [interpreter, "-B", "-m", "scripts.ops.ci_suite", name, str(output)],
                timeout=1200,
                env={"PYTEST_ADDOPTS": "", "PYTEST_PLUGINS": ""},
            )
        except Failure as exc:
            if output.is_file():
                try:
                    exc.details = json.loads(output.read_text())
                except (ValueError, OSError):
                    pass
            raise
        require(output.is_file(), "Missing pytest evidence", 6)
        data = json.loads(output.read_text())
        require(
            data["complete"] is True and data["passed"] > 0, "Incomplete pytest evidence", 6
        )
        return data


def paired():
    data = json.loads(
        execute(
            [tasks.NEMO, "-B", "-m", "scripts.ops.sdk_evidence", "--compare-v1"], timeout=180
        )
    )
    require(data["historical_match"] is True, "Synthetic observations changed", 6)
    return data
