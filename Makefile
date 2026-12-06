.PHONY: setup lint test up down demo run-backend run-cli run-frontend gen-types

export UV_CACHE_DIR ?= $(CURDIR)/.cache/uv
unexport ARGS

ifeq ($(OS),Windows_NT)
NPM := npm.cmd
else
NPM := npm
endif

setup:
	uv sync --locked --group spikes
	$(NPM) --prefix frontend ci

lint:
	uv run --offline --no-sync --no-env-file ruff check .
	uv run --offline --no-sync --no-env-file ruff format --check .
	uv run --offline --no-sync --no-env-file mypy
	$(NPM) --prefix frontend run lint

test: export TMPDIR ?= $(CURDIR)/.cache
test:
	uv run --offline --no-sync --no-env-file python -c "import pytest, sys; from pathlib import Path; Path('.cache').mkdir(exist_ok=True); status = pytest.main(['tests', '-o', 'cache_dir=.cache/pytest']); sys.exit(0 if status == pytest.ExitCode.NO_TESTS_COLLECTED else status)"
	$(NPM) --prefix frontend test

up:
	docker compose up --build -d --wait

demo:
	uv run --offline --no-sync --no-env-file python -m conductor.demo

down:
	docker compose down

run-backend:
	uv run --locked uvicorn conductor.api.main:app --reload

run-cli: export CONDUCTOR_CLI_ARGS := $(value ARGS)
run-cli:
	@uv run --offline --no-sync --no-env-file python -m conductor.cli

run-frontend:
	$(NPM) --prefix frontend run dev

gen-types:
	uv run --offline --no-sync --no-env-file python -c "import json; from pathlib import Path; from conductor.api.main import app; Path('.cache').mkdir(exist_ok=True); Path('.cache/openapi.json').write_text(json.dumps(app.openapi()), encoding='utf-8')"
	$(NPM) --prefix frontend run gen-types

.PHONY: eval-smoke eval-tasks eval-reviewer
eval-smoke eval-tasks eval-reviewer: export CONDUCTOR_EVAL_ARGS := $(value ARGS)
eval-smoke:
	uv run --offline --no-sync --no-env-file python -m eval.run_tasks --split dev --limit 8

eval-tasks:
	uv run --offline --no-sync --no-env-file python -m eval.run_tasks

eval-reviewer:
	uv run --offline --no-sync --no-env-file python -m eval.run_reviewer

.PHONY: eval-memory
eval-memory: export CONDUCTOR_EVAL_ARGS := $(value ARGS)
eval-memory:
	uv run --offline --no-sync --no-env-file python -m eval.run_memory
