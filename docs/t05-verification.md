# T05 manual recovery check

Run the canonical cloud-plan demo with the configured free-tier LLM, fixture search and fixture pages. This check consumes live LLM quota. Use an idle local API port 8000 and one backend process against the project database. The fault setting applies to each task submitted to that backend, so submit only the verification task during this session.

## Start the verification backend

In PowerShell at the repository root, with the owner's provider credentials already configured in the ignored environment file:

```powershell
docker compose up -d --wait postgres
$env:TOOLS_MODE = 'fixture'
$env:EVAL_MODE = 'live'
$env:LLM_PROVIDER = 'gemini'
$env:FAULT_INJECTION = '{"tool":"web_search","mode":"error_once"}'
$env:CACHE_DIR = Join-Path $PWD ('.cache/t05-manual-' + [guid]::NewGuid().ToString('N'))
make run-backend
```

If using the project's native PostgreSQL instance, use its configured host, port and password and omit the Compose command. Wait for application startup. A fresh cache makes a previously recorded LLM response insufficient to pass this check.

## Submit the unchanged demo and verify one task

Open a second PowerShell terminal at the repository root with the same database settings.

```powershell
$json = make run-cli ARGS="run 'Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com.'"
$cliExit = $LASTEXITCODE
$run = ($json -join [Environment]::NewLine) | ConvertFrom-Json
$run | Select-Object id,status,error,warnings,totals | Format-List
if ($cliExit -ne 0) { throw "Task failed. Record this task ID and error." }
$env:PYTHONPATH = '.'
uv run --offline --no-sync --no-env-file python tests/t05_fault_check.py $run.id
if ($LASTEXITCODE -ne 0) { throw "Recovery acceptance was not established for this task." }
Get-Content -Raw -Encoding UTF8 -LiteralPath "workspace/$($run.id)/report.md"
```

The read-only checker matches the task ID to its SQL tool events, checkpoint, CLI/API result and UTF-8 report. It requires a `web_search` invocation with the executor's `injected_error`, followed by successful, nonempty source evidence from the same research subtask in its accepted review. It prints event sequence numbers and attempt numbers. Equal attempt numbers demonstrate recovery inside the specialist loop. A higher attempt number shows a later specialist execution. It also requires measured uncached LLM usage and a completed report whose digest matches an accepted Writer receipt.

A plan declaration alone proves nothing about execution. If the model uses only direct URL fetches, the checker reports an inconclusive run even if the report is correct. Record the task ID and outcome. Any owner-authorized repeat uses the same canonical goal and a fresh cache. No automatic repeats are necessary.

Inspect the report for source URLs, supported claims, annual totals (Boreal $810, Harbor $960, Summit $1,260), and an evidence-based recommendation. Compare the email warning with the actual attempted or declared action. Record usage and the checker output. Stop the verification backend with Ctrl+C before using the service for other tasks. In that terminal clear the temporary settings:

```powershell
Remove-Item Env:FAULT_INJECTION, Env:CACHE_DIR, Env:EVAL_MODE, Env:TOOLS_MODE, Env:LLM_PROVIDER -ErrorAction SilentlyContinue
```

## Review and failure semantics

The initial review is mandatory for successful specialist output. The configured review-cycle limit counts subsequent revisions. Failure retries and revisions have independent budgets across the whole subtask. Every specialist dispatch receives a new attempt number and tool allowance. Provider transport retries remain within the shared live-call policy and task deadline. Invalid or unavailable review assessments fail the subtask. Exhausted budgets fail the task until T06.

The Writer's logical `report.md` is a private per-attempt candidate until review accepts its contents. The service verifies the digest, publishes through the sandbox's atomic writer, and reads back the public artifact before marking the Writer done. A failed task can expose a previously accepted partial report. Rejected bytes remain private drafts. An OS write already committed cannot be rolled back by cancellation.

Email-only skips do not receive a review or unlock dependencies. A combined report-and-email step is reviewed for the report and truthful delivery status. A blocked email remains blocked across later attempts. Low-confidence plans retain the T04 pre-dispatch failure behavior.
