"""Binlog directory statistics and closed-file retention routines."""

from __future__ import annotations

import os
import time
from typing import Any


def collect_binlog_stats(binlog_dir: str) -> dict[str, Any]:
    """Collect aggregate stats for regular files in a binlog directory."""
    files_count = 0
    bytes_total = 0
    newest_mtime = 0.0

    if not os.path.isdir(binlog_dir):
        return {
            "files_count": 0,
            "bytes_total": 0,
            "newest_mtime": 0.0,
            "newest_file": "",
        }

    newest_file = ""
    for name in sorted(os.listdir(binlog_dir)):
        path = os.path.join(binlog_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            stat_result = os.stat(path)
        except OSError:
            continue
        files_count += 1
        bytes_total += stat_result.st_size
        if stat_result.st_mtime >= newest_mtime:
            newest_mtime = stat_result.st_mtime
            newest_file = name

    return {
        "files_count": files_count,
        "bytes_total": bytes_total,
        "newest_mtime": newest_mtime,
        "newest_file": newest_file,
    }


def apply_retention(binlog_dir: str, retention_days: int, close_after_seconds: int) -> dict[str, Any]:
    """Delete closed binlog files older than retention threshold.

    Retention is limited to files in ``binlog_dir``. The newest file is always
    preserved to avoid deleting an active or recently rotated stream target.
    """
    now_ts = time.time()
    retention_seconds = retention_days * 86400

    result: dict[str, Any] = {
        "retention_deleted_files": 0,
        "retention_deleted_bytes": 0,
        "retention_errors": [],
        "retention_checked_files": 0,
    }

    if not os.path.isdir(binlog_dir):
        return result

    all_files: list[tuple[str, float, int]] = []
    for name in sorted(os.listdir(binlog_dir)):
        path = os.path.join(binlog_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            stat_result = os.stat(path)
        except OSError:
            continue
        all_files.append((path, stat_result.st_mtime, stat_result.st_size))

    if not all_files:
        return result

    all_files.sort(key=lambda item: item[1])
    newest_path = all_files[-1][0]

    for file_path, mtime, size in all_files:
        result["retention_checked_files"] += 1

        if file_path == newest_path:
            continue

        age_seconds = now_ts - mtime
        if age_seconds < close_after_seconds:
            continue

        if age_seconds < retention_seconds:
            continue

        try:
            os.unlink(file_path)
            result["retention_deleted_files"] += 1
            result["retention_deleted_bytes"] += size
        except OSError as exc:
            result["retention_errors"].append(f"{file_path}: {exc}")

    return result
