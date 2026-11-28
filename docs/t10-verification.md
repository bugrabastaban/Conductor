# T10 owner verification

T10 is accepted and closed. M2 is achieved. The owner completed the browser-only demo, and the persisted evidence and offline checks passed. [Final acceptance record](#final-owner-acceptance)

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
- Deterministic frontend tests with mocked API responses covered Modify, Reject, and memory deletion. The isolated Compose browser run exercised Approve with FakeLLM. The owner live run is recorded separately below.

## Analytics contract and correction verification

The owner approved an additive extension to SPEC §10.3 for the two charts required by §11.1. `GET /analytics/summary` returns `latency_by_event_type` entries with `event_type`, `p50_ms`, `p95_ms`, and `sample_count`, and `tasks_over_time` entries with `date` and `count`. The calculation of the existing summary metrics is preserved.

- Latency uses the existing linear percentile interpolation on persisted observations for tasks in the selected cohort. `llm_call` includes billed live responses, including invalid structured responses, and legacy successful calls with a positive recorded value and no billing flag. LLM cache responses, cache misses, and nonbillable failures are excluded. `tool_call` includes charged successes and failures. Executor time can include local processing of a search cache hit. Approval gates, uncharged calls, and replay cache misses are excluded. Simulated email delivery is excluded because the receipt trace cannot distinguish a new write from recovery. Each eligible row is counted once independently of SSE replay. Approval wait remains a separate metric, and parent spans are excluded. Missing, negative, and nonfinite latency is omitted, and an eligible measured zero is retained. Categories appear in canonical event type order and require at least one sample.
- Every selected task contributes once to its UTC creation date regardless of status. The inclusive `from` and exclusive `to` select the same cohort as the other metrics. Explicit bounds set the first or last intersecting UTC day, and open bounds use the first or last populated day. Up to 366 days are zero-filled. Wider ranges include all populated dates, with gaps in the line where dates are omitted. Dates are sorted, daily counts sum to the selected task total, and an empty cohort returns empty series.
- `make lint` passed. With provider credentials cleared and an isolated pytest temporary directory, the final `make test` passed 392 backend tests in 104.95 seconds and 50 frontend tests in 23.75 seconds. Focused analytics checks passed 15 backend and 8 frontend tests. The first full run passed all backend tests and failed one existing approval dialog visibility assertion. The unchanged frontend suite and the full rerun both passed. `npm.cmd --prefix frontend run build` passed. Repeating `make gen-types` produced identical output. Windows PowerShell 5.1 parsed all six single-line startup commands.
- The isolated PostgreSQL 16.14 check used a session in `America/Los_Angeles`. Five seeded tasks had mixed statuses. An offset-aware half-open filter included three tasks, excluded the exact upper bound and the instant immediately before the lower bound, and returned daily counts of `2, 0, 1` for November 27–29 UTC. LLM p50/p95 were `200 / 470 ms` and tool p50/p95 were `40 / 76 ms`, with three samples each. The check also covered empty and wide sparse ranges and confirmed that approval wait remained separate and that event latency followed task creation filtering.
- Both Docker images rebuilt. Chrome used the production Nginx frontend and the isolated FastAPI/PostgreSQL API. All four charts rendered, and the new charts and filtered state matched the API. Keyboard-accessible data tables, measured zero, empty states, reduced motion, and both themes at 1024 and 1440 px were checked. Eight automated axe A/AA scans reported zero violations. The five screenshots are under `.cache/t10-analytics/screenshots/`. This browser verification used Chrome and deterministic data.

## Final owner acceptance

The owner completed the T10 browser-only procedure on 2026-11-28 with Vite, the local PostgreSQL-backed API, live Gemini, fixture tools, a fresh cache, and memory enabled. The owner verified the historical Tasks list and global SSE, live graph and timeline, graph visibility and controls, keyboard drawer controls, approval badge and pause labels, browser approval and automatic continuation, all four completed stages and subtasks, and the formatted Markdown preview, Copy, Download, and normal **Stream ended** label. The owner also verified Trace Explorer filters and ancestor retention, tool and model evidence, the four Analytics cards and four charts with date filters and empty states, Memory search and source-run navigation, reload persistence, both themes, layout at 1024 px and desktop width, keyboard focus, and reduced motion.

### Independent persisted verification

| Check | Result |
|---|---|
| Task | `17b6f0b4-ce26-49ca-9c3a-e60214114177` belongs to `demo`, matches the canonical cloud comparison goal, and completed with memory enabled, no warnings, and a null error. Confidence was 0.95. |
| Plan and checkpoints | All 29 checkpoints were read. The final plan matched the stored plan and passed validation. Dependencies were `s1 → s2 → s3 → s4`, assigned to Researcher, Analyst, report Writer, and delivery Writer. The recorded tools were fixture search, calculator, report write, and the declared sensitive delivery on s4. All four outcomes were done, with zero execution retries or review revisions. Reviewer v4 accepted all four on attempt 1 at 1.0. Supervisor and Researcher used v2, Analyst v1, and Writer v3. |
| Approval | Exactly one `sensitive_tool` approval, `aeff907b2a63a7ba7dc02087ba8a4f8e4516f4d3ecc392b668d672fa7c90322f`, resolved with `approve` for s4, attempt 1, occurrence `1:1`. The persisted note was “Reviewed the proposed email and verified the cloud plan costs. Approved for simulated delivery during T10 owner acceptance.” The paused checkpoint, trusted approval, and executed arguments matched the exact invocation, including the expected fixture recipient. |
| Delivery | The paused checkpoint had no delivery receipt. Trace 61 recorded the gate, 67 the request, 68 the decision, and 73 the single successful authorized delivery after resumption. The approval-derived artifact `outbox/bbefcce7f9cd3785f05f39970ad0d9b9cb0ccb099ff950ed7a9ab00b546f78c9.json` matched the approved arguments byte-for-byte. Its recorded modification time was after approval. Its SHA-256 was `f23a3c1a8a00ecf1b117073d0aa7785294c0b2a6da8462ab17a01806c2551339`. The s4 receipt referenced the accepted s3 report digest. The approved email body adds an introduction and preserves the report content, omitting the generated footer. Delivery was simulated. |
| Report and grounding | The accepted draft, published `report.md`, checkpoint result, PostgreSQL result, and UTF-8 FastAPI response result matched byte-for-byte. SHA-256 was `8ee5e4a53b7fb660050066a5836f325b10df4cf041cc0fc6dc87e49b670e725f`. The recorded search matched the three fictional fixture results. Calculator calls at trace 31, 33, and 35 confirmed Boreal USD 810, Harbor USD 960, and Summit USD 1,260 for five seats and 12 months. Boreal is the least expensive and the report's recommendation. |
| Trace and replay | Sequences 1–92 were continuous and had one root. Every child referred to a preceding event in the same task, and the API tree returned all 92 nodes. Completion at trace 88 preceded extraction at 90 and the memory record at 91. The persisted SSE journal replayed 102 frames from `e:615` through `e:717`. Reconnection from `e:716` returned one frame and from `e:717` returned an empty terminal stream. The unused `e:691` is consistent with the recorder allocating a cursor before deduplicating the re-entered approval span. There was no gap in trace sequence. Both email traces masked the recipient and body. The checked trace payloads were within the size limit, and scans found zero raw email addresses or configured provider keys. |
| Billing and timing | All 16 billable Gemini calls reconciled at list prices to 20,812 input and 3,004 output tokens, for **23,816 tokens** and **USD 0.0137536**. The final graph checkpoint held 20,173 input and 2,922 output tokens and USD 0.0133569. Post-completion memory extraction added 639 input and 82 output tokens and USD 0.0003967. Persisted active duration was 36,640 ms including a 2,640 ms memory phase. The 246,184.362 ms approval wait was separate, consistent with the last segment's saved active elapsed time and the roughly 283-second wall interval. |

PostgreSQL checks used read-only sessions. Chroma metadata and documents were read through SQLite in read-only mode. Loopback GET requests to the already-running backend and Vite proxy timed out during independent verification. The existing FastAPI routes were exercised in-process against the same read-only PostgreSQL data, with startup and the task service disabled. Those requests independently verified the task, approval, trace tree, analytics, and terminal replay response shapes and values. The owner verified their live browser behavior.

### Filtered analytics

The requested interval from `2026-11-28T00:00:00Z` inclusive to `2026-11-29T00:00:00Z` exclusive still contained exactly this run. The independent SQL cohort and trace calculations matched the API. Total and terminal tasks were both 1, success was 1/1, mean cost was USD 0.0137536, and escalation and sensitive-tool escalation were each 1/1. All other triggers were 0/1. The daily count was one on November 28 UTC.

| Eligible event type | p50 (ms) | p95 (ms) | Samples |
|---|---:|---:|---:|
| `llm_call` | 2,156.5 | 2,777 | 16 |
| `tool_call` | 0 | 12 | 5 |

The five executor samples were one search, three calculator calls, and one report write. The p50 of zero came from recorded observations. The gate and simulated delivery stayed outside this distribution under SPEC §10.3. Cost attribution in USD reconciled to the total with no unattributed balance.

| Agent | USD |
|---|---:|
| Supervisor | 0.0013383 |
| Researcher | 0.0009673 |
| Analyst | 0.0021440 |
| Writer | 0.0051337 |
| Reviewer | 0.0037736 |
| Memory | 0.0003967 |

### Memory

The initial retrieval trace and graph state had zero memories. The extraction response matched both Chroma documents, including their categories and text. Both records belonged to `demo` and referenced the accepted task. The order-derived IDs matched the two trace 91 IDs. Post-completion memory writing finished with no outstanding staging record or warning.

| Kind | Stable ID | Contents |
|---|---|---|
| `task_summary` | `dff6c664c3455d69bf583a310c59ee8973e7f18926bb100ecc3ea23526d3f0c4` | Summarizes the 12-month comparison for five users, report, and delivery. |
| `approach` | `a6f4ff7ed95f8dcf8b539a6ef469f8b41d7c95d84fe9c1e04128fd761a6bb12b` | Lists search, calculator, report writing, and delivery in generic terms. |

### Closure checks and limitations

- With provider credentials cleared, `make lint` passed Ruff, formatting on 129 files, mypy on 62 source files, ESLint, and TypeScript. `make test` passed on the first closure run, with 392 backend tests in 143.94 seconds and 50 frontend tests in 29.97 seconds. The production frontend build passed, and `make gen-types` produced no diff.
- The owner observed that dark-mode charts appeared incomplete in initial screenshots and rendered after animations settled. Cross-browser behavior remains unverified. The live run covered Approve. Modify, Reject, and memory deletion remain covered by deterministic frontend tests. The prior approval-dialog visibility failure passed later unchanged runs, including closure.
- The Researcher recorded three source URLs, and the final report omitted explicit URLs. The report inferred suitability for a standard team and used broad collaboration wording. The fixtures establish costs, storage, and support, but do not establish team needs or additional collaboration features.
- Both memories refer to the simulated delivery in ordinary email terms. The approach is generic. This run demonstrates extraction and storage. Behavioral adoption and usefulness remain evaluation topics, and T08 retains the owner-approved behavioral exception.
- The owner's demo used Vite and the local PostgreSQL API. The earlier isolated Compose browser verification used FakeLLM and fixture tools. Closure made no new provider calls and made no changes to historical tasks, approvals, traces, checkpoints, Chroma records, or artifacts.
