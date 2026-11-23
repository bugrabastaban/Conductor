.PHONY: setup lint test

setup:
	uv sync --locked --group spikes

lint:
	uv run --offline --no-sync --no-env-file ruff check .
	uv run --offline --no-sync --no-env-file ruff format --check .
	uv run --offline --no-sync --no-env-file mypy

test:
	uv run --offline --no-sync --no-env-file python -c "import pytest, sys; status = pytest.main(['tests']); sys.exit(0 if status == pytest.ExitCode.NO_TESTS_COLLECTED else status)"
