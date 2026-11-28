# T10 owner verification

T10 is implemented. The owner browser run and final persisted evidence verification are pending. M2 remains pending.

## Start the application

Run the commands from the repository root in Windows PowerShell 5.1. Use the configured free-tier LLM credentials in the backend's ignored `.env`. Keep fixture tools enabled so the demo uses fictional pricing data and a simulated delivery.

```powershell
make setup
```

Start PostgreSQL in the backend terminal. Use one backend process for the configured database.

```powershell
docker compose up -d --wait postgres
```

Start the local backend. A fresh cache lets you observe the live transitions and consumes provider quota on cache misses.

```powershell
$env:TOOLS_MODE='fixture'; $env:EVAL_MODE='live'; $env:CACHE_DIR=Join-Path $PWD ('.cache/t10-owner-' + [guid]::NewGuid().ToString('N')); Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue; make run-backend
```

Start the frontend in a second terminal at the repository root.

```powershell
make run-frontend
```

Check health through the frontend proxy and open Tasks.

```powershell
curl.exe --fail --silent --show-error http://127.0.0.1:5173/api/health
```

```powershell
Start-Process 'http://127.0.0.1:5173/tasks'
```

## Run the demo in the browser

1. Open **New task**, select **Cloud plan comparison**, keep **Use memory** enabled, and select **Create task** once. The task uses the default user ID `demo`. Memory-enabled tasks can retrieve that user's existing lessons during planning and save new lessons after completion.
2. Record the new task ID from the Run View URL. Watch the graph and timeline without refreshing. Inspect a node with Enter and close its drawer with Escape. Check that all validated dependencies are visible and that zoom controls and Fit View work.
3. At **Awaiting approval**, check the pending badge, the waiting subtask label, and the paused stage. Open **Review approval** or select this run in **Approvals**. The queue can contain older requests. Check the task ID, reason, context, proposed tool, recipient, subject, and body against the new run.
4. Select **Approve**, review the confirmation, and select **Confirm approve** once. You can add an optional note. The A shortcut opens the same confirmation when enabled. The final decision still requires confirmation. Leave unrelated approvals untouched.
5. Select **Open run** and watch the existing task resume. Confirm all expected subtasks finish and the final report appears. Try **Copy** and **Download**. The preview formats Markdown, and both actions use the original report text. The terminal connection label should read **Stream ended**. The Tasks screen uses a separate global stream.
6. Select **Open trace**. Expand the task's branches and inspect a tool invocation and a model call. Check tool input and output, prompt and response, status, and metrics. Apply an agent or status filter and confirm that it keeps the matching events' ancestors. Existing masking and truncation markers should remain visible.
7. Open **Analytics** and check the four summary cards and all four charts. Use **View data** on **Cost by agent**, **Escalations by trigger**, **Latency p50 / p95 by event type**, and **Tasks over time**. Check the latency values in milliseconds and their sample counts. The daily counts should sum to **Total tasks** and include any zero-activity dates in a short selected range with activity. Apply a UTC range including the new run with **From** inclusive and **Before** exclusive, then try a range that contains no tasks. Check that the cards and charts update together and that empty panels explain the absence of data. An unfiltered cohort may include earlier runs.
8. Open **Memory** for user `demo`. Wait until the run has finished draining events, then use **Refresh** if extraction was still finishing. Find a lesson whose source link points to the new task and search for part of its wording. This checks storage, listing, and search. Leave existing memories in place.
9. Reload a completed run, its trace, and the resolved approval. Check that the report and recorded decision remain available. Change theme, reload to verify persistence, and check both themes at 1024 px and your normal desktop width. Check keyboard focus and the reduced-motion preference.
10. Record the task ID, approval ID, final status, any visual issues, and the available analytics and memory evidence in [the project log](log.md). T10 and M2 close only after the owner browser run and the independent persisted evidence check.

## Implementation verification

- `make lint` passed. `make test` passed with provider credentials cleared, with 382 backend and 45 frontend tests. `npm.cmd --prefix frontend run build` passed and `make gen-types` produced no diff. Windows PowerShell 5.1 parsed all six startup commands.
- The backend and frontend Docker images built. In an isolated Compose project, Chrome used the Nginx frontend and real FastAPI and PostgreSQL 16.14 services with FakeLLM, fixture tools, and fake embeddings. A browser-submitted task reached approval, created no outbox artifact before confirmation, and completed with exactly one authorized simulated artifact. The downloaded report matched the API result and published file. The task stream provided 91 frames and an empty terminal replay from `e:92`. Trace inspection, real analytics, persisted memory search, and reloads passed.
- Both themes passed headless Chrome checks at 1024 and 1440 px. Twenty-five automated axe scans found zero A/AA violations. Verified keyboard focus, the disableable approval shortcuts, scrollable trace evidence, reduced motion, and theme persistence. The tested dark graph zoom icon measured 15.34:1 contrast. All three nodes and the non-adjacent dependency were visible. Local offline screenshots are under `.cache/t10-browser/screenshots/`.
- Several outcome paths, including modified and rejected approvals and memory deletions, were verified in deterministic frontend tests with mocked API responses. The Compose browser run exercised Approve. Cross-browser checks, the owner's live provider run, and final owner persisted evidence are pending.

## Analytics contract and correction verification

The owner approved an additive extension to SPEC §10.3 for the two charts required by §11.1. `GET /analytics/summary` returns `latency_by_event_type` entries with `event_type`, `p50_ms`, `p95_ms`, and `sample_count`, and `tasks_over_time` entries with `date` and `count`. The calculation of the existing summary metrics is preserved.

- Latency uses the existing linear percentile interpolation on persisted observations for tasks in the selected cohort. `llm_call` includes billed live responses, including invalid structured responses, and legacy successful calls with a positive recorded value and no billing flag. LLM cache responses, cache misses, and nonbillable failures are excluded. `tool_call` includes charged successes and failures. Executor time can include local processing of a search cache hit. Approval gates, uncharged calls, and replay cache misses are excluded. Simulated email delivery is excluded because the receipt trace cannot distinguish a new write from recovery. Each eligible row is counted once independently of SSE replay. Approval wait remains a separate metric, and parent spans are excluded. Missing, negative, and nonfinite latency is omitted, and an eligible measured zero is retained. Categories appear in canonical event type order and require at least one sample.
- Every selected task contributes once to its UTC creation date regardless of status. The inclusive `from` and exclusive `to` select the same cohort as the other metrics. Explicit bounds set the first or last intersecting UTC day, and open bounds use the first or last populated day. Up to 366 days are zero-filled. Wider ranges include all populated dates, with gaps in the line where dates are omitted. Dates are sorted, daily counts sum to the selected task total, and an empty cohort returns empty series.
- `make lint` passed. With provider credentials cleared and an isolated pytest temporary directory, the final `make test` passed 392 backend tests in 104.95 seconds and 50 frontend tests in 23.75 seconds. Focused analytics checks passed 15 backend and 8 frontend tests. The first full run passed all backend tests and failed one existing approval dialog visibility assertion. The unchanged frontend suite and the full rerun both passed. `npm.cmd --prefix frontend run build` passed. Repeating `make gen-types` produced identical output. Windows PowerShell 5.1 parsed all six single-line startup commands.
- The isolated PostgreSQL 16.14 check used a session in `America/Los_Angeles`. Five seeded tasks had mixed statuses. An offset-aware half-open filter included three tasks, excluded the exact upper bound and the instant immediately before the lower bound, and returned daily counts of `2, 0, 1` for November 27–29 UTC. LLM p50/p95 were `200 / 470 ms` and tool p50/p95 were `40 / 76 ms`, with three samples each. The check also covered empty and wide sparse ranges and confirmed that approval wait remained separate and that event latency followed task creation filtering.
- Both Docker images rebuilt. Chrome used the production Nginx frontend and the isolated FastAPI/PostgreSQL API. All four charts rendered, and the new charts and filtered state matched the API. Keyboard-accessible data tables, measured zero, empty states, reduced motion, and both themes at 1024 and 1440 px were checked. Eight automated axe A/AA scans reported zero violations. The five screenshots are under `.cache/t10-analytics/screenshots/`. Browser verification used Chrome and deterministic data. The owner live browser run and final persisted evidence verification are pending.
