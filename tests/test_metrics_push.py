"""Tests for metrics payload and push behavior."""

from __future__ import annotations

from urllib.error import URLError

from mysql_binlog_archiver.metrics_push import build_metrics_payload, push_metrics


def test_build_metrics_payload_contains_expected_metrics() -> None:
    payload = build_metrics_payload(
        [
            {
                "source_fqdn": "mysql-01.example.com",
                "status": "running",
                "source_reachable": True,
                "files_count": 3,
                "bytes_total": 1024,
                "last_error_ts": 0,
                "last_success_ts": 1700000000,
            }
        ]
    )

    assert "mysqlbinlog_archiver_stream_up" in payload
    assert "mysqlbinlog_archiver_source_reachable" in payload
    assert "mysqlbinlog_archiver_binlog_files" in payload
    assert "mysqlbinlog_archiver_binlog_bytes" in payload


def test_push_metrics_disabled() -> None:
    ok, message = push_metrics(url="", payload="x", timeout_seconds=1, retries=0)
    assert ok is True
    assert message == "disabled"


def test_push_metrics_retries_and_fails(monkeypatch) -> None:
    def _raise(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise URLError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", _raise)

    ok, message = push_metrics(
        url="http://127.0.0.1:65535/api/v1/import/prometheus",
        payload="metric 1\n",
        timeout_seconds=1,
        retries=1,
    )

    assert ok is False
    assert "connection refused" in message.lower()
