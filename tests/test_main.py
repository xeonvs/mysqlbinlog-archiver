"""Tests for CLI parser and maintain command behavior."""

from __future__ import annotations

from argparse import Namespace
from pathlib import Path

from mysql_binlog_archiver.__main__ import build_parser, run_maintain


def test_build_parser_commands() -> None:
    parser = build_parser()

    stream_args = parser.parse_args(
        [
            "stream",
            "--instance",
            "/tmp/instance.json",
            "--state-dir",
            "/tmp/state",
            "--log-dir",
            "/tmp/log",
        ]
    )
    assert stream_args.command == "stream"

    maintain_args = parser.parse_args(
        [
            "maintain",
            "--instances-dir",
            "/tmp/instances",
            "--state-dir",
            "/tmp/state",
            "--reports-dir",
            "/tmp/reports",
            "--retention-days",
            "14",
            "--close-after-seconds",
            "900",
            "--retention-interval-seconds",
            "900",
            "--metrics-interval-seconds",
            "300",
        ]
    )
    assert maintain_args.command == "maintain"


def test_run_maintain_empty_instances_dir(tmp_path: Path) -> None:
    instances_dir = tmp_path / "instances"
    state_dir = tmp_path / "state"
    reports_dir = tmp_path / "reports"
    instances_dir.mkdir()

    args = Namespace(
        instances_dir=str(instances_dir),
        state_dir=str(state_dir),
        reports_dir=str(reports_dir),
        retention_days=14,
        close_after_seconds=900,
        retention_interval_seconds=900,
        metrics_interval_seconds=300,
        metrics_url="",
        metrics_timeout_seconds=5,
        metrics_retries=2,
        precheck_timeout_seconds=3,
    )

    result = run_maintain(args)

    assert result == 0
    assert (reports_dir / "maintain-latest.json").exists()
