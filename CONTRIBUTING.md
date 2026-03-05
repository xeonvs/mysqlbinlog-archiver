# Contributing

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e '.[dev]'
python -m pip install pylint
```

## Validation checklist

Run before opening a pull request:

```bash
.venv/bin/python -m py_compile src/mysql_binlog_archiver/*.py
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy src
.venv/bin/python -m pytest -q
.venv/bin/python -m pylint src/mysql_binlog_archiver
```

## Contribution rules

- Keep runtime behavior deterministic.
- Add or update tests for behavioral changes.
- Keep docs in sync with CLI and config changes.
- Avoid introducing non-stdlib runtime dependencies unless justified.
