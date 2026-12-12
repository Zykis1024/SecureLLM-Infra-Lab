"""Common boundaries for local operations. Standard library only during bootstrap."""

import fcntl
import json
import os
import re
import signal
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[2]
OUT = Path("artifacts/phase-3.6")


class Failure(Exception):
    def __init__(self, code, hint, raw=None):
        self.code, self.hint, self.raw = code, hint, raw


def require(ok, hint, code=4):
    if not ok:
        raise Failure(code, hint)


def safe(path):
    require(
        path.absolute() == path.resolve()
        and path.resolve() != ROOT
        and ROOT in path.resolve().parents,
        "Invalid project path",
    )
    return path


def atomic(path, data):
    safe(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


@contextmanager
def lock(wait=4):
    # The directory inode stays stable even when manual.json is replaced.
    safe(OUT).mkdir(parents=True, exist_ok=True)
    fd = os.open(OUT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        deadline = monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                require(monotonic() < deadline, "Operation busy. Retry after the current task.")
                sleep(0.08)
        yield
    finally:
        os.close(fd)


def execute(args, timeout=20, env=None):
    """Only predefined argument lists. Caller projects any output before display."""
    child = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("SECURELLM_", "COMPOSE_", "UV_", "MAKE", "PYTHON"))
    }
    child.update(UV_CACHE_DIR=str(ROOT / ".uv-cache"), PYTHONDONTWRITEBYTECODE="1")
    child.update(env or {})
    try:
        p = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=child,
            start_new_session=True,
            text=True,
            errors="replace",
        )
    except OSError:
        raise Failure(3, "Prerequisite unavailable. Run make doctor.") from None
    try:
        output, _ = p.communicate(timeout=timeout)
    except BaseException as exc:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.communicate(timeout=25)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate(timeout=5)
        if isinstance(exc, subprocess.TimeoutExpired):
            raise Failure(124, "Timed out. Check make diagnose.", 124) from None
        raise
    if p.returncode:
        raise Failure(
            124 if p.returncode == 124 else 6,
            "Command failed. Check prerequisites and run the indicated step.",
            p.returncode,
        )
    return output.strip()


def cleanup(remove):
    # No recursive deletion. Only bytecode beside an existing, tracked source.
    files = execute(
        ["git", "ls-files", "-z", "--", "app", "evaluation", "integration", "scripts", "tests"]
    ).split("\0")
    items = []
    for file in files:
        src = Path(file)
        if src.suffix != ".py" or not src.is_file():
            continue
        folder = safe(src.parent / "__pycache__")
        for path in folder.glob(src.stem + ".cpython-*.pyc"):
            safe(path)
            if (
                re.fullmatch(
                    re.escape(src.stem) + r"\.cpython-\d+(?:\.opt-\d+)?\.pyc", path.name
                )
                and path.is_file()
                and path.stat().st_nlink == 1
            ):
                items.append(path)
    counts = {}
    for path in items:
        key = str(path.parts[0])
        counts[key] = counts.get(key, 0) + 1
    if remove:
        try:
            for path in items:
                safe(path).unlink(missing_ok=True)
                require(not path.exists(), "Cache cleanup incomplete", 7)
        except OSError:
            raise Failure(7, "Cache cleanup incomplete. Check local permissions.") from None
    return dict(
        action="deleted" if remove else "preview",
        scope="tracked Python modules only",
        count=len(items),
        by_root=counts,
        bytes_before=None if remove else sum(f.stat().st_size for f in items),
        protected="environments, data, evidence and Docker resources",
    )
