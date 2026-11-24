# T04 verification

## Automated checks

From the repository root, run `make lint` and `make test`. For just the graph, specialists, task lifecycle and CLI, run `uv run --offline --no-sync --no-env-file python -m pytest -q tests/test_graph.py tests/test_task_lifecycle.py`. These tests use FakeLLM, fixture tools, SQLite, an in-memory checkpointer and temporary workspaces. Event barriers exercise overlapping branches and cancellation. The PostgreSQL check below is separate.

## Owner-run live fixture demo

Start a single backend on the normal development database. Commands are for PowerShell in the repository root. Configure the selected free-tier LLM key in the ignored `.env` file. The search and fetch tools use local fictional fixtures. Run the following in the first terminal.

```powershell
docker compose up -d --wait postgres
$env:TOOLS_MODE = 'fixture'
$env:EVAL_MODE = 'live'
$env:LLM_PROVIDER = 'gemini'
make run-backend
```

In a second terminal run the demo and inspect the actual task and report.

```powershell
$demo = make run-cli ARGS="run 'Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com.'" | Out-String | ConvertFrom-Json
$demo | ConvertTo-Json -Depth 12
Invoke-RestMethod "http://127.0.0.1:8000/tasks/$($demo.id)"
Get-Content -Raw -LiteralPath "workspace/$($demo.id)/report.md"
```

Check the calculations against the fixture pages. For five seats over twelve months the totals including setup are Boreal $810, Harbor $960 and Summit $1,260. Check the recommendation, report path, task status, warnings and subtasks. A verified write and matching non-empty artifact are required for successful report delivery. A writer may have produced a partial report on a failed task. A gated call and a declaration without an attempted call have distinct warnings. Neither produces an outbox artifact. Report quality and adherence to the request still require human inspection.

## Separate local PostgreSQL check with FakeLLM

Use an idle local port 8000 and a dedicated database named `conductor_t04_verify`. Stop the demo backend before using that port. The helper hardcodes loopback, the verification database name, fixture tools and a scripted provider. The production service, PostgreSQL checkpointer and workspace code are used. Artifacts and cache entries go under `.cache/t04-postgres-check/`. From the repository root, create the verification database once in a local PostgreSQL installation or with Compose:

```powershell
docker compose up -d --wait postgres
docker compose exec -T postgres createdb -U conductor conductor_t04_verify
```

In each terminal, set `$env:PYTHONPATH = '.'`. Set `POSTGRES_PORT` and `POSTGRES_PASSWORD` in the shell to the local database's values if they differ from the project defaults. The helper deliberately ignores `.env`. In terminal one:

```powershell
uv run --offline --no-sync --no-env-file python tests/t04_postgres_check.py serve
```

In terminal two:

```powershell
uv run --offline --no-sync --no-env-file python tests/t04_postgres_check.py lock
make run-cli ARGS="run 'Compare the three cloud plans and email the recommendation.'"
uv run --offline --no-sync --no-env-file python tests/t04_postgres_check.py inspect
```

The lock check must report that a competing service was refused before recovery. Stop the verification backend with Ctrl+C. Run `inspect` again while it is stopped, then restart `serve` and repeat the CLI and `inspect` commands. Verify that the two task IDs differ. Each stored checkpoint must match its task, SQL result and report file. Each run must retain exactly two tool events, one successful write and one gated email attempt, with zero approval rows and no outbox. Reopening a checkpoint requires no graph invocation. Cached model responses contribute zero new live usage.

## Execution and recovery behavior

- PostgreSQL supports one execution service per database. A session advisory lock on the checkpointer connection protects startup recovery. Use one backend worker, including during deployment and database maintenance. CLI clients submit to the running API. SQLite is an injected test backend for a single lifespan.
- A task has one checkpoint thread. The coordinator claims up to `max_parallel` pending subtasks in plan order. Workers return outcomes keyed by subtask ID. The reducer accepts identical duplicates and rejects conflicting updates. After the wave joins, the coordinator computes totals and the next ready set. Only `done` satisfies dependencies.
- The service independently claims at most `max_concurrent_tasks` queued rows. Shutdown cancels active graphs. Startup fails prior planning/running tasks with `interrupted`, preserves awaiting-approval tasks and dispatches queued work. Interrupted graphs are never replayed automatically.
- Before T06, a plan below the confidence threshold fails with `approval_required` before dispatch. For sensitive actions the executor emits its normal gate signal. A skipped email-only step cannot unlock dependents. A combined report/email step can finish with a warning once the report is verified. Blocked required inputs fail the task and any verified partial report remains available.
- Tool counts come from actual executor requests, including gated or refused attempts. Handler effects are checked separately. Provider usage includes corrective planning attempts. Missing metadata is flagged, cached responses are excluded from live usage, and duration is elapsed execution time.
- Cooperative cancellation stops scheduling and awaits asynchronous workers. Deadline checks run before workspace commits and before task progress is published. An OS call already in progress can finish after the deadline, and a committed write cannot be rolled back by cancellation. A failed task can therefore leave an artifact. Completion always requires a matching write receipt and content digest.
