# Configuration Reference

## Stream command

`mysql-binlog-archiver stream`

Required arguments:

- `--instance`
- `--state-dir`
- `--log-dir`

Optional arguments:

- `--backoff-initial-seconds` (default: `5`, minimum effective value: `1`)
- `--backoff-max-seconds` (default: `300`)

Behavior notes:

- Stream loop is long-running and retries indefinitely with bounded exponential backoff.
- Per-source state is written to `<state-dir>/<source_id>.json`.

## Maintain command

`mysql-binlog-archiver maintain`

Required arguments:

- `--instances-dir`
- `--state-dir`
- `--reports-dir`
- `--retention-days`
- `--close-after-seconds`
- `--retention-interval-seconds`
- `--metrics-interval-seconds`

Optional arguments:

- `--metrics-url` (default: empty, push disabled)
- `--metrics-timeout-seconds` (default: `5`)
- `--metrics-retries` (default: `2`)
- `--precheck-timeout-seconds` (default: `3`)

Behavior notes:

- Maintain run is one cycle per invocation.
- Report is written to `<reports-dir>/maintain-latest.json`.
- Global maintain state is written to `<state-dir>/_maintain.json`.

## Instance JSON fields

Required fields:

- `source_fqdn`: source hostname for labels/diagnostics.
- `source_id`: local identifier used in state filenames and logs.
- `connect_host`: MySQL endpoint host or IP.
- `defaults_file`: path to mysql defaults-extra-file.
- `binlog_dir`: destination directory for raw binlog files.

Optional fields:

- `port`: MySQL endpoint port (default: `3306`).
- `server_id`: mysqlbinlog connection server-id (default: `4242`).
- `bootstrap_policy`: `latest`, `oldest`, or `explicit` (default: `latest`).
- `bootstrap_file`: used when `bootstrap_policy=explicit`.

## Stream state fields (common)

Commonly observed keys in `<source_id>.json`:

- `status`: `starting`, `running`, `connectivity`, `degraded`, or `disk_full`.
- `last_error_type`: includes `auth`, `connectivity`, `connectivity_bootstrap`, `source_gap`, `disk_full`, `permission`, `bootstrap`, `process`, `unexpected_exit`.
- `last_error_message`, `last_error_ts`.
- `last_success_ts`, `last_success_iso`.
- `stream_start_file`, `pid`, `last_exit_code`.
- `updated_at`.

## Maintain state/report fields (common)

`_maintain.json` typically includes:

- `last_run_ts`, `last_run_iso`.
- `last_metrics_attempt_ts`, `last_metrics_push_ts`, `last_metrics_push_iso`.
- `last_metrics_success`, `last_metrics_error`.
- `instances_total`, `updated_at`.

`maintain-latest.json` typically includes:

- `generated_at`, `instances_total`.
- `metrics_url_enabled`, `metrics_due`, `metrics_success`, `metrics_error`.
- `instances`: per-source rows with reachability, status, size, and timestamps.
