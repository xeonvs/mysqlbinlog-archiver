"""Tests for stream runtime helpers."""

from __future__ import annotations

from mysql_binlog_archiver.streamer import (
    StreamInstance,
    _build_command,
    _classify_bootstrap_error,
    _classify_error,
)


def test_classify_bootstrap_error_connectivity() -> None:
    result = _classify_bootstrap_error("Can't connect to MySQL server on 'host' (110)")
    assert result == "connectivity_bootstrap"


def test_classify_bootstrap_error_generic() -> None:
    result = _classify_bootstrap_error("bootstrap policy explicit requires bootstrap_file")
    assert result == "bootstrap"


def test_classify_process_error_variants() -> None:
    assert _classify_error("Access denied for user") == "auth"
    assert _classify_error("No space left on device") == "disk_full"
    assert _classify_error("Permission denied") == "permission"
    assert _classify_error("connection refused") == "connectivity"
    assert _classify_error("requested to start from unknown file") == "source_gap"


def test_build_command_defaults_file_first() -> None:
    instance = StreamInstance(
        source_fqdn="mysql-01.example.com",
        source_id="mysql-01.example.com",
        connect_host="mysql-01.example.com",
        port=3306,
        server_id=4242,
        defaults_file="/etc/mysqlbinlog_archiver/instances/mysql-01.example.com.my.cnf",
        binlog_dir="/opt/backups/mysql-01.example.com/mysql/binlog",
        bootstrap_policy="latest",
        bootstrap_file="",
    )

    cmd = _build_command(instance, "mysql-bin.000123")

    assert cmd[0] == "mysqlbinlog"
    assert cmd[1].startswith("--defaults-extra-file=")
    assert "--read-from-remote-server" in cmd
    assert "--raw" in cmd
    assert "--stop-never" in cmd
