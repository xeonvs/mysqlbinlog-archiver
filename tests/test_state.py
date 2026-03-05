"""Tests for atomic state file helpers."""

from __future__ import annotations

import json
from pathlib import Path

from mysql_binlog_archiver.state import read_state, update_state, write_state_atomic


def test_write_and_read_state_roundtrip(tmp_path: Path) -> None:
    state_path = tmp_path / "state" / "source.json"
    payload = {"status": "running", "last_success_ts": 100}

    write_state_atomic(str(state_path), payload)

    loaded = read_state(str(state_path))
    assert loaded["status"] == "running"
    assert loaded["last_success_ts"] == 100


def test_read_state_invalid_json_returns_empty(tmp_path: Path) -> None:
    state_path = tmp_path / "broken.json"
    state_path.write_text("{invalid", encoding="utf-8")

    assert read_state(str(state_path)) == {}


def test_update_state_merges_patch(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    write_state_atomic(str(state_path), {"status": "starting"})

    updated = update_state(str(state_path), {"status": "running", "pid": 123})

    assert updated["status"] == "running"
    assert updated["pid"] == 123
    assert "updated_at" in updated
    json.loads(state_path.read_text(encoding="utf-8"))
