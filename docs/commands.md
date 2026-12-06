# Commands and configuration

Start with the [credential-free showcase](../README.md#quick-start). Run the commands below from the repository root and continue only after each command succeeds.

## Execution modes

| Mode | How it runs | Credentials and data |
|---|---|---|
| Scripted showcase | `make demo` starts a separate Compose project. FakeLLM and fictional tools exercise the real graph, Reviewer, checkpoints, and browser approval. | No provider keys required. State stays in the showcase volumes. |
| Evaluation replay | `EVAL_MODE=replay` serves matching cached responses and fails on a cache miss. CI replays recorded task and Reviewer outcomes with fixture tools. | Use a matching cache and the documented [replay inputs](../tests/fixtures/ci-replay/README.md). |
| Live providers | The regular stack uses `EVAL_MODE=live` and the configured model provider. | Supply your own provider keys and check [quotas and budget](budget.md). |

## Local stack and shutdown

Run `make up` for the regular stack. It waits for health checks. Its default UI is at `http://127.0.0.1:5173`, the API uses port `8000`, and PostgreSQL uses `5432`. The separately runnable showcase uses `http://127.0.0.1:5174` and produces a Boreal recommendation for the fictional pricing exercise.

Use `FRONTEND_PORT`, `BACKEND_PORT`, and `POSTGRES_PORT` in the shell before starting the regular stack if the default ports are taken. Set `SHOWCASE_PORT` before running the showcase, for example:

```powershell
$env:SHOWCASE_PORT='15174'
make demo
```

Stop either project from the checkout. Its volumes are retained.

```powershell
docker compose -p conductor-showcase -f docker-compose.yml -f docker-compose.demo.yml down
make down
```

## Live-provider setup

Create a local environment file in PowerShell.

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

In `.env`, set `EVAL_MODE=live` and keep `TOOLS_MODE=fixture` for fictional search results. Set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`, or set `LLM_PROVIDER=groq` and `GROQ_API_KEY`. Run `make up` to apply the settings and submit a goal in the regular UI. For live search, set `TOOLS_MODE=live` and supply `TAVILY_API_KEY`. Live evaluation with an independent Judge also requires the other model provider’s key. The local MiniLM weights may download on first use. [Environment template](../.env.example) · [Provider budget](budget.md)

## Development and command reference

Run Make targets from the repository root. For development, use local PostgreSQL or start just the database with `docker compose up -d --wait postgres`. Run the development backend and frontend in separate terminals. The Vite proxy targets the local API. Stop the corresponding Compose backend or frontend before using the same ports for development.

| Command | Purpose |
|---|---|
| `make setup` | Install locked Python and frontend dependencies |
| `make up` / `make down` | Start and stop the regular Compose stack |
| `make demo` | Start the isolated showcase and wait for browser approval |
| `make run-backend` / `make run-frontend` | Start the reloadable API and Vite development servers |
| `make run-cli` | Invoke the CLI with `ARGS` containing the `plan` or `run` subcommand and a quoted goal. `run` requires the local API. |
| `make gen-types` | Regenerate TypeScript types from the backend OpenAPI schema |
| `make lint` / `make test` | Run static checks and deterministic backend and frontend tests |
| `make eval-smoke ARGS=--dry-run` | Preview the dev smoke selection's request budget |
| `make eval-smoke` / `make eval-tasks` | Evaluate the dev smoke subset or the golden task set using the configured mode and cache |
| `make eval-reviewer` / `make eval-memory` | Evaluate labeled Reviewer cases or paired runs with memory off and on |
| `uv run --offline --no-sync --no-env-file python -m eval.gate_check --help` | Show the report and test-evidence arguments for the offline regression checker |

Use a matching cache for replay. Check the budget with `ARGS=--dry-run` before an authorized live evaluation, and retain reports from each revision and configuration. [Makefile](../Makefile) · [Evaluation setup](t11-verification.md) · [Regression checker](t12-gate-checker.md)
