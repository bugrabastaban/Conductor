.PHONY: setup lint test up down run-backend

export UV_CACHE_DIR ?= $(CURDIR)/.cache/uv

setup:
	uv sync --locked --group spikes

lint:
	uv run --offline --no-sync --no-env-file ruff check .
	uv run --offline --no-sync --no-env-file ruff format --check .
	uv run --offline --no-sync --no-env-file mypy

test: export TMPDIR ?= $(CURDIR)/.cache
test:
	uv run --offline --no-sync --no-env-file python -c "import pytest, sys; from pathlib import Path; Path('.cache').mkdir(exist_ok=True); status = pytest.main(['tests', '-o', 'cache_dir=.cache/pytest']); sys.exit(0 if status == pytest.ExitCode.NO_TESTS_COLLECTED else status)"

up:
	docker compose up --build -d --wait

down:
	docker compose down

run-backend:
	uv run --locked uvicorn conductor.api.main:app --reload
