PYTHON ?= python3

.PHONY: lint typecheck test check compile

lint:
	ruff check .

typecheck:
	mypy src

test:
	pytest -q

compile:
	$(PYTHON) -m py_compile src/mysql_binlog_archiver/*.py

check: lint typecheck test compile
