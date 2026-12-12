"""The batch image carries a source record outside the working directory."""

import json
import re
from pathlib import Path

from evaluation.dataset import ROOT, sha

RECORD = Path("/opt/securellm/build-source.json")


def image_source(record=RECORD, root=ROOT):
    data = json.loads(record.read_text())
    revision = data["revision"]
    digest = data["inputs_sha256"]
    if not (
        data["schema"] == 1
        and data["clean"] is True
        and re.fullmatch("[0-9a-f]{40}", revision)
        and int(revision, 16)
        and re.fullmatch("[0-9a-f]{64}", digest)
        and int(digest, 16)
        and data["lock_sha256"] == sha(root / "uv.lock")
    ):
        raise ValueError("invalid build source")
    return dict(
        git_commit=revision,
        git_worktree_dirty=False,
        source_kind="image-build",
        build_inputs_sha256=digest,
    )
