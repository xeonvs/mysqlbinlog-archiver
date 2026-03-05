"""Atomic JSON state helpers for stream and maintenance workflows."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    """
    Convert current UTC time into ISO 8601 timestamp.
    """
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_state(path: str) -> dict[str, Any]:
    """Read JSON state file and return an object-safe dict fallback."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def write_state_atomic(path: str, data: dict[str, Any]) -> None:
    """Write state atomically by fsyncing a temp file then replacing target."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2) + "\n"
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp-state-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def update_state(path: str, patch: dict[str, Any]) -> dict[str, Any]:
    """Merge patch into state file and refresh ``updated_at`` timestamp."""
    current = read_state(path)
    current.update(patch)
    current["updated_at"] = utc_now_iso()
    write_state_atomic(path, current)
    return current
