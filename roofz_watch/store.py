"""Persistence of the seen-listing state.

Maps listing id (as a string, since JSON object keys are strings) to the stage
that listing was last observed in.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def load(path: Path) -> dict:
    """Return stored state, or an empty dict if it is missing or unreadable.

    A corrupt file is treated as empty rather than fatal: the next run reseeds
    and at worst re-alerts, whereas raising would leave the agent permanently
    dead with no listings reaching the user.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(path: Path, state: dict) -> None:
    """Write state atomically.

    Serializing before opening the file means an unserializable value raises
    without having touched the existing state, and the temp-file-plus-rename
    means an interrupted write cannot leave truncated state behind. Either
    would otherwise make every listing look new on the next run.
    """
    payload = json.dumps(state, indent=2, sort_keys=True)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    handle, temp_path = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(temp_path, path)
    except BaseException:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise
