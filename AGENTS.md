# Repository Guidelines

## Project Scope

This repository contains only the standalone Python runtime for MySQL binlog archiving.
Focus changes on runtime behavior, packaging, tests, and operator documentation.

## Runtime Standards

- Use `python3` for all commands and tooling.
- Preserve deterministic behavior in retry loops and state updates.
- Keep runtime dependencies minimal and standard-library-first.
- Keep CLI contracts stable unless a breaking change is explicitly approved.

## Docstring Standards

- Add module-level docstrings for runtime modules.
- Add class docstrings for non-trivial classes and dataclasses.
- Add function/method docstrings for non-trivial logic.
- Simple helper functions shorter than 15 lines may omit docstrings.
- All docstrings must be clear English.

## Security and Logging

- Never log raw credentials or secret payloads.
- Keep secrets out of process arguments when possible.
- Sanitize diagnostics and examples to avoid accidental secret disclosure.
- Keep error messages actionable; avoid stack traces in normal operational logs.

## Quality Workflow

Before committing:

1. `.venv/bin/python -m py_compile src/mysql_binlog_archiver/*.py`
2. `.venv/bin/python -m ruff check .`
3. `.venv/bin/python -m mypy src`
4. `.venv/bin/python -m pytest -q`
5. `.venv/bin/python -m pylint src/mysql_binlog_archiver`

Keep changes small, reversible, and well tested.
Do not commit with unresolved lint warnings or errors from Ruff/Pylint.
