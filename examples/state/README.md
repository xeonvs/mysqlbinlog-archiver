# State Files

This directory documents expected runtime state artifacts.

## Per-source stream state

File pattern:

- `<source_id>.json`

Common fields:

- `status`
- `stream_start_file`
- `pid`
- `last_success_ts`
- `last_error_type`
- `last_error_message`
- `updated_at`

## Global maintain state

File name:

- `_maintain.json`

Common fields:

- `last_run_ts`
- `last_metrics_attempt_ts`
- `last_metrics_success`
- `last_metrics_error`
- `instances_total`
- `updated_at`
