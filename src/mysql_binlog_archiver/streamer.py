"""Async mysqlbinlog stream supervision with state tracking and retry behavior."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .state import read_state, update_state


@dataclass
class StreamInstance:
    """Normalized stream instance configuration loaded from instance JSON."""

    source_fqdn: str
    source_id: str
    connect_host: str
    port: int
    server_id: int
    defaults_file: str
    binlog_dir: str
    bootstrap_policy: str
    bootstrap_file: str


def _utc_now_epoch() -> float:
    return time.time()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_instance(path: str) -> StreamInstance:
    """Load one stream instance definition from JSON file."""
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)

    return StreamInstance(
        source_fqdn=str(raw["source_fqdn"]),
        source_id=str(raw["source_id"]),
        connect_host=str(raw["connect_host"]),
        port=int(raw.get("port", 3306)),
        server_id=int(raw.get("server_id", 4242)),
        defaults_file=str(raw["defaults_file"]),
        binlog_dir=str(raw["binlog_dir"]),
        bootstrap_policy=str(raw.get("bootstrap_policy", "latest")),
        bootstrap_file=str(raw.get("bootstrap_file", "")).strip(),
    )


def _classify_error(text: str) -> str:
    """Map mysqlbinlog stderr text into a stable operational error category."""
    lowered = text.lower()
    if "access denied" in lowered:
        return "auth"
    if "no space left on device" in lowered or "disk quota exceeded" in lowered:
        return "disk_full"
    if "edquot" in lowered or "enospc" in lowered:
        return "disk_full"
    if "read-only file system" in lowered:
        return "disk_full"
    if "permission denied" in lowered:
        return "permission"
    if "can't connect" in lowered or "connection refused" in lowered or "timed out" in lowered:
        return "connectivity"
    if "could not find first log file" in lowered or "requested to start from" in lowered:
        return "source_gap"
    return "process"


def _classify_bootstrap_error(exc_text: str) -> str:
    """Classify bootstrap-stage exceptions into connectivity-specific or generic types.

    This classifier is used only when start file resolution fails before mysqlbinlog
    process launch. Network reachability failures must be separated from generic
    bootstrap errors so state/alerts can distinguish source-down from config/input
    problems.
    """
    lowered = exc_text.lower()
    if "can't connect" in lowered or "connection refused" in lowered or "timed out" in lowered:
        return "connectivity_bootstrap"
    return "bootstrap"


def _query_binary_logs(defaults_file: str) -> list[str]:
    """Query source MySQL for available binary log files using mysql client."""
    cmd = [
        "mysql",
        f"--defaults-extra-file={defaults_file}",
        "--batch",
        "--skip-column-names",
        "--execute",
        "SHOW BINARY LOGS",
    ]
    completed = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"SHOW BINARY LOGS failed: {completed.stderr.strip()}")

    files: list[str] = []
    for line in completed.stdout.splitlines():
        parts = line.strip().split()
        if not parts:
            continue
        files.append(parts[0])
    if not files:
        raise RuntimeError("SHOW BINARY LOGS returned empty list")
    return files


def _select_start_file(instance: StreamInstance, state_data: dict[str, Any]) -> str:
    """Resolve binlog file to start streaming from based on state/bootstrap policy."""
    from_state = str(state_data.get("stream_start_file", "")).strip()
    if from_state:
        return from_state

    if instance.bootstrap_policy == "explicit":
        if not instance.bootstrap_file:
            raise RuntimeError("bootstrap policy explicit requires bootstrap_file")
        return instance.bootstrap_file

    files = _query_binary_logs(instance.defaults_file)
    if instance.bootstrap_policy == "oldest":
        return files[0]
    if instance.bootstrap_policy not in {"latest", "oldest", "explicit"}:
        raise RuntimeError(f"unsupported bootstrap policy: {instance.bootstrap_policy}")

    return files[-1]


def _build_command(instance: StreamInstance, start_file: str) -> list[str]:
    """Build mysqlbinlog command line for long-running remote raw stream mode."""
    result_prefix = instance.binlog_dir
    if not result_prefix.endswith("/"):
        result_prefix += "/"

    return [
        "mysqlbinlog",
        f"--defaults-extra-file={instance.defaults_file}",
        "--read-from-remote-server",
        "--raw",
        "--stop-never",
        f"--connection-server-id={instance.server_id}",
        f"--result-file={result_prefix}",
        start_file,
    ]


async def _read_stream(stream: asyncio.StreamReader | None, logger: logging.Logger) -> str:
    if stream is None:
        return ""
    chunks: list[str] = []
    while True:
        line = await stream.readline()
        if not line:
            break
        decoded = line.decode(errors="replace").rstrip()
        if decoded:
            chunks.append(decoded)
            logger.warning("mysqlbinlog: %s", decoded)
    return "\n".join(chunks)


def _build_logger(log_dir: str, source_id: str) -> logging.Logger:
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger(f"mysqlbinlog_archiver.{source_id}")
    logger.setLevel(logging.INFO)
    logger.handlers = []

    file_handler = logging.FileHandler(os.path.join(log_dir, f"{source_id}.log"))
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(file_handler)

    return logger


async def run_stream_loop(
    instance_path: str,
    state_dir: str,
    log_dir: str,
    backoff_initial_seconds: int,
    backoff_max_seconds: int,
) -> None:
    """Run endless stream supervision loop for one source instance.

    The loop resolves bootstrap start position, starts mysqlbinlog, records
    lifecycle transitions in state, classifies failures, and retries with
    bounded exponential backoff and jitter. It never returns under normal
    operation and relies on service manager lifecycle for stop/restart.
    """
    instance = load_instance(instance_path)
    os.makedirs(instance.binlog_dir, exist_ok=True)
    os.makedirs(state_dir, exist_ok=True)

    logger = _build_logger(log_dir, instance.source_id)
    state_path = os.path.join(state_dir, f"{instance.source_id}.json")

    backoff = max(1, backoff_initial_seconds)

    while True:
        state_data = read_state(state_path)

        try:
            start_file = _select_start_file(instance, state_data)
        except Exception as exc:
            error_type = _classify_bootstrap_error(str(exc))
            update_state(
                state_path,
                {
                    "source_fqdn": instance.source_fqdn,
                    "status": "connectivity" if error_type == "connectivity_bootstrap" else "degraded",
                    "last_error_type": error_type,
                    "last_error_message": str(exc),
                    "last_error_ts": _utc_now_epoch(),
                },
            )
            logger.error("Failed to resolve start binlog file (type=%s): %s", error_type, str(exc))
            await asyncio.sleep(backoff + random.uniform(0, 1))
            backoff = min(backoff_max_seconds, backoff * 2)
            continue

        command = _build_command(instance, start_file)
        update_state(
            state_path,
            {
                "source_fqdn": instance.source_fqdn,
                "status": "starting",
                "stream_start_file": start_file,
                "last_start_ts": _utc_now_epoch(),
            },
        )

        logger.info("Starting stream from file %s", start_file)
        logger.info("Command: %s", " ".join(command))

        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        update_state(
            state_path,
            {
                "status": "running",
                "pid": process.pid,
                "last_success_ts": _utc_now_epoch(),
                "last_success_iso": _utc_now_iso(),
                "last_error_type": "",
                "last_error_message": "",
            },
        )

        try:
            stdout_task = asyncio.create_task(_read_stream(process.stdout, logger))
            stderr_task = asyncio.create_task(_read_stream(process.stderr, logger))
            rc = await process.wait()
            _ = await stdout_task
            stderr_output = await stderr_task
        except asyncio.CancelledError:
            process.terminate()
            raise

        error_type = "unexpected_exit" if rc == 0 else _classify_error(stderr_output)
        update_state(
            state_path,
            {
                "status": (
                    "disk_full"
                    if error_type == "disk_full"
                    else ("connectivity" if error_type == "connectivity" else "degraded")
                ),
                "pid": 0,
                "last_exit_code": rc,
                "last_error_type": error_type,
                "last_error_message": (stderr_output or f"mysqlbinlog exited with code {rc}")[:2000],
                "last_error_ts": _utc_now_epoch(),
            },
        )

        logger.error("Stream process exited with code %s (type=%s)", rc, error_type)
        await asyncio.sleep(backoff + random.uniform(0, 1))
        backoff = min(backoff_max_seconds, backoff * 2)
