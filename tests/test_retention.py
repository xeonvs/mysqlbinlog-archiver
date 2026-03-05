"""Tests for binlog retention behavior."""

from __future__ import annotations

import os
import time
from pathlib import Path

from mysql_binlog_archiver.retention import apply_retention, collect_binlog_stats


def _touch_with_mtime(path: Path, mtime: float) -> None:
    path.write_bytes(b"x")
    os.utime(path, (mtime, mtime))


def test_collect_stats_missing_dir() -> None:
    stats = collect_binlog_stats("/tmp/definitely-not-existing-mysqlbinlog-archiver")
    assert stats["files_count"] == 0
    assert stats["bytes_total"] == 0


def test_apply_retention_keeps_newest_file(tmp_path: Path) -> None:
    now = time.time()
    old1 = tmp_path / "mysql-bin.000001"
    old2 = tmp_path / "mysql-bin.000002"
    newest = tmp_path / "mysql-bin.000003"

    _touch_with_mtime(old1, now - (20 * 86400))
    _touch_with_mtime(old2, now - (19 * 86400))
    _touch_with_mtime(newest, now - 60)

    result = apply_retention(str(tmp_path), retention_days=14, close_after_seconds=30)

    assert result["retention_deleted_files"] == 2
    assert newest.exists()


def test_apply_retention_skips_recently_modified(tmp_path: Path) -> None:
    now = time.time()
    old_file = tmp_path / "mysql-bin.000010"
    active_file = tmp_path / "mysql-bin.000011"

    _touch_with_mtime(old_file, now - (30 * 86400))
    _touch_with_mtime(active_file, now - 5)

    result = apply_retention(str(tmp_path), retention_days=14, close_after_seconds=900)

    assert result["retention_deleted_files"] == 1
    assert active_file.exists()
