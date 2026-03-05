"""Prometheus exposition payload builder and HTTP push helper."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from typing import Any


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _as_epoch(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return 0.0
        try:
            return float(cleaned)
        except ValueError:
            return 0.0
    return 0.0


def build_metrics_payload(instances: list[dict[str, Any]]) -> str:
    """Render per-source runtime metrics into Prometheus text exposition."""
    lines: list[str] = [
        "# HELP mysqlbinlog_archiver_stream_up Stream state (1=running,0=not running).",
        "# TYPE mysqlbinlog_archiver_stream_up gauge",
        "# HELP mysqlbinlog_archiver_source_reachable "
        "Source connectivity probe (1=reachable,0=unreachable).",
        "# TYPE mysqlbinlog_archiver_source_reachable gauge",
        "# HELP mysqlbinlog_archiver_binlog_files Files count in binlog directory.",
        "# TYPE mysqlbinlog_archiver_binlog_files gauge",
        "# HELP mysqlbinlog_archiver_binlog_bytes Total bytes in binlog directory.",
        "# TYPE mysqlbinlog_archiver_binlog_bytes gauge",
        "# HELP mysqlbinlog_archiver_last_error_ts_seconds Last error timestamp as unix seconds.",
        "# TYPE mysqlbinlog_archiver_last_error_ts_seconds gauge",
        "# HELP mysqlbinlog_archiver_last_success_ts_seconds Last success timestamp as unix seconds.",
        "# TYPE mysqlbinlog_archiver_last_success_ts_seconds gauge",
    ]

    for instance in instances:
        source = _escape_label(str(instance.get("source_fqdn", "unknown")))
        labels = f'source="{source}"'

        status = str(instance.get("status", "")).strip().lower()
        stream_up = 1 if status == "running" else 0
        reachable = 1 if bool(instance.get("source_reachable", False)) else 0
        files_count = int(instance.get("files_count", 0))
        bytes_total = int(instance.get("bytes_total", 0))
        last_error_ts = _as_epoch(instance.get("last_error_ts"))
        last_success_ts = _as_epoch(instance.get("last_success_ts"))

        lines.append(f"mysqlbinlog_archiver_stream_up{{{labels}}} {stream_up}")
        lines.append(f"mysqlbinlog_archiver_source_reachable{{{labels}}} {reachable}")
        lines.append(f"mysqlbinlog_archiver_binlog_files{{{labels}}} {files_count}")
        lines.append(f"mysqlbinlog_archiver_binlog_bytes{{{labels}}} {bytes_total}")
        lines.append(f"mysqlbinlog_archiver_last_error_ts_seconds{{{labels}}} {last_error_ts}")
        lines.append(f"mysqlbinlog_archiver_last_success_ts_seconds{{{labels}}} {last_success_ts}")

    return "\n".join(lines) + "\n"


def push_metrics(url: str, payload: str, timeout_seconds: int, retries: int) -> tuple[bool, str]:
    """POST metrics payload with bounded retries and non-fatal error reporting."""
    if not url.strip():
        return True, "disabled"

    body = payload.encode("utf-8")
    request = urllib.request.Request(
        url=url,
        data=body,
        method="POST",
        headers={"Content-Type": "text/plain; version=0.0.4"},
    )

    attempts = max(1, retries + 1)
    last_error = ""

    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds):
                return True, "ok"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
            if attempt == attempts:
                break
            time.sleep(min(5, attempt))

    return False, last_error
