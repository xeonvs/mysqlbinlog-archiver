"""CLI entrypoint for mysqlbinlog archiver stream and maintenance routines."""

from __future__ import annotations

import argparse
import asyncio
import glob
import logging
import os
import socket
import time
from datetime import datetime, timezone
from typing import Any

from .metrics_push import build_metrics_payload, push_metrics
from .retention import apply_retention, collect_binlog_stats
from .state import read_state, update_state, write_state_atomic
from .streamer import load_instance, run_stream_loop


def _logger() -> logging.Logger:
    logger = logging.getLogger("mysqlbinlog_archiver")
    logger.setLevel(logging.INFO)
    logger.handlers = []
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def _utc_now_epoch() -> float:
    return time.time()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _probe_source(connect_host: str, port: int, timeout_seconds: int) -> tuple[bool, str]:
    try:
        with socket.create_connection((connect_host, port), timeout=timeout_seconds):
            return True, ""
    except OSError as exc:
        return False, str(exc)


def _is_due(last_ts: Any, interval_seconds: int, now_ts: float) -> bool:
    if interval_seconds <= 0:
        return True
    if last_ts is None:
        return True
    try:
        last = float(last_ts)
    except (TypeError, ValueError):
        return True
    return now_ts - last >= interval_seconds


def run_maintain(args: argparse.Namespace) -> int:
    """Run one maintenance cycle for all configured stream instances.

    The cycle performs source reachability probes, conditional retention cleanup,
    stats collection, state/report persistence, and optional metrics push.
    It is designed to keep going across per-instance failures and report
    degraded states rather than aborting the whole run.
    """
    logger = _logger()

    os.makedirs(args.state_dir, exist_ok=True)
    os.makedirs(args.reports_dir, exist_ok=True)

    instances_paths = sorted(glob.glob(os.path.join(args.instances_dir, "*.json")))
    if not instances_paths:
        logger.warning("No instances found in %s", args.instances_dir)

    now_ts = _utc_now_epoch()
    metrics_rows: list[dict[str, Any]] = []

    for instance_path in instances_paths:
        try:
            instance = load_instance(instance_path)
        except Exception as exc:
            logger.error("Failed to load instance file %s: %s", instance_path, exc)
            metrics_rows.append(
                {
                    "source_fqdn": os.path.basename(instance_path),
                    "status": "config_error",
                    "source_reachable": False,
                    "files_count": 0,
                    "bytes_total": 0,
                    "last_error_ts": _utc_now_epoch(),
                    "last_success_ts": 0,
                }
            )
            continue
        state_path = os.path.join(args.state_dir, f"{instance.source_id}.json")
        state_data = read_state(state_path)

        source_reachable, source_error = _probe_source(
            connect_host=instance.connect_host,
            port=instance.port,
            timeout_seconds=args.precheck_timeout_seconds,
        )

        retention_result = {
            "retention_deleted_files": 0,
            "retention_deleted_bytes": 0,
            "retention_errors": [],
            "retention_checked_files": 0,
        }

        if _is_due(state_data.get("last_retention_ts"), args.retention_interval_seconds, now_ts):
            retention_result = apply_retention(
                binlog_dir=instance.binlog_dir,
                retention_days=args.retention_days,
                close_after_seconds=args.close_after_seconds,
            )
            state_data["last_retention_ts"] = now_ts

        stats_after = collect_binlog_stats(instance.binlog_dir)

        merged = {
            "source_fqdn": instance.source_fqdn,
            "source_id": instance.source_id,
            "source_reachable": source_reachable,
            "source_last_probe_error": source_error,
            "files_count": stats_after["files_count"],
            "bytes_total": stats_after["bytes_total"],
            "newest_file": stats_after["newest_file"],
            "newest_mtime": stats_after["newest_mtime"],
            "last_retention_deleted_files": retention_result["retention_deleted_files"],
            "last_retention_deleted_bytes": retention_result["retention_deleted_bytes"],
            "last_retention_errors": retention_result["retention_errors"],
            "last_retention_checked_files": retention_result["retention_checked_files"],
            "last_maintain_ts": now_ts,
            "last_maintain_iso": _utc_now_iso(),
        }

        state_data.update(merged)
        write_state_atomic(state_path, state_data)

        metrics_rows.append(
            {
                "source_fqdn": instance.source_fqdn,
                "status": state_data.get("status", "unknown"),
                "source_reachable": source_reachable,
                "files_count": stats_after["files_count"],
                "bytes_total": stats_after["bytes_total"],
                "last_error_ts": state_data.get("last_error_ts", 0),
                "last_success_ts": state_data.get("last_success_ts", 0),
            }
        )

        logger.info(
            "Maintained %s: reachable=%s files=%s bytes=%s deleted=%s",
            instance.source_fqdn,
            source_reachable,
            stats_after["files_count"],
            stats_after["bytes_total"],
            retention_result["retention_deleted_files"],
        )

    maintain_state_path = os.path.join(args.state_dir, "_maintain.json")
    maintain_state = read_state(maintain_state_path)

    metrics_due = _is_due(maintain_state.get("last_metrics_push_ts"), args.metrics_interval_seconds, now_ts)
    metrics_pushed = False
    metrics_error = ""

    if args.metrics_url.strip() and metrics_due:
        payload = build_metrics_payload(metrics_rows)
        ok, result = push_metrics(
            url=args.metrics_url,
            payload=payload,
            timeout_seconds=args.metrics_timeout_seconds,
            retries=args.metrics_retries,
        )
        metrics_pushed = ok
        metrics_error = "" if ok else result
        if ok:
            maintain_state["last_metrics_push_ts"] = now_ts
            maintain_state["last_metrics_push_iso"] = _utc_now_iso()
            logger.info("Metrics push successful")
        else:
            logger.warning("Metrics push failed: %s", result)

    update_state(
        maintain_state_path,
        {
            "last_run_ts": now_ts,
            "last_run_iso": _utc_now_iso(),
            "last_metrics_attempt_ts": now_ts,
            "last_metrics_success": metrics_pushed,
            "last_metrics_error": metrics_error,
            "instances_total": len(metrics_rows),
        },
    )

    report = {
        "generated_at": _utc_now_iso(),
        "instances_total": len(metrics_rows),
        "metrics_url_enabled": bool(args.metrics_url.strip()),
        "metrics_due": metrics_due,
        "metrics_success": metrics_pushed,
        "metrics_error": metrics_error,
        "instances": metrics_rows,
    }
    report_path = os.path.join(args.reports_dir, "maintain-latest.json")
    write_state_atomic(report_path, report)

    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build and return CLI argument parser for stream and maintain commands."""
    parser = argparse.ArgumentParser(description="MySQL binlog archiver runtime")
    subparsers = parser.add_subparsers(dest="command", required=True)

    stream_parser = subparsers.add_parser("stream", help="Run one source stream supervisor")
    stream_parser.add_argument("--instance", required=True)
    stream_parser.add_argument("--state-dir", required=True)
    stream_parser.add_argument("--log-dir", required=True)
    stream_parser.add_argument("--backoff-initial-seconds", type=int, default=5)
    stream_parser.add_argument("--backoff-max-seconds", type=int, default=300)

    maintain_parser = subparsers.add_parser("maintain", help="Run retention and optional metrics push")
    maintain_parser.add_argument("--instances-dir", required=True)
    maintain_parser.add_argument("--state-dir", required=True)
    maintain_parser.add_argument("--reports-dir", required=True)
    maintain_parser.add_argument("--retention-days", type=int, required=True)
    maintain_parser.add_argument("--close-after-seconds", type=int, required=True)
    maintain_parser.add_argument("--retention-interval-seconds", type=int, required=True)
    maintain_parser.add_argument("--metrics-interval-seconds", type=int, required=True)
    maintain_parser.add_argument("--metrics-url", default="")
    maintain_parser.add_argument("--metrics-timeout-seconds", type=int, default=5)
    maintain_parser.add_argument("--metrics-retries", type=int, default=2)
    maintain_parser.add_argument("--precheck-timeout-seconds", type=int, default=3)

    return parser


def main() -> int:
    """Dispatch CLI command to the corresponding runtime workflow."""
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "stream":
        asyncio.run(
            run_stream_loop(
                instance_path=args.instance,
                state_dir=args.state_dir,
                log_dir=args.log_dir,
                backoff_initial_seconds=args.backoff_initial_seconds,
                backoff_max_seconds=args.backoff_max_seconds,
            )
        )
        return 0

    if args.command == "maintain":
        return run_maintain(args)

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
