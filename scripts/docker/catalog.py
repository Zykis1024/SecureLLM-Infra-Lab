"""Select local images explicitly without editing the pinned Compose file."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory

_selection = ContextVar("compose_images", default=None)


def active():
    return _selection.get()


def extra_files():
    selected = active()
    return ["-f", str(selected[1])] if selected else []


@contextmanager
def select(images, profiles, target):
    services = {key: {"image": images[target(key)]["versioned_reference"]} for key in profiles}
    with TemporaryDirectory(prefix="securellm-override-") as directory:
        path = Path(directory) / "images.json"
        path.write_text(json.dumps({"services": services}))
        token = _selection.set((images, path))
        try:
            yield
        finally:
            _selection.reset(token)
