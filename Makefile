.PHONY: setup lint test up down run-backend run-cli

export UV_CACHE_DIR ?= $(CURDIR)/.cache/uv
unexport ARGS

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

run-cli: export CONDUCTOR_CLI_ARGS := $(value ARGS)
run-cli:
	@uv run --offline --no-sync --no-env-file python -m conductor.cli
