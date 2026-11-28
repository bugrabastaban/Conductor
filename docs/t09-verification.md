# T09 owner verification

T09 is accepted and closed. The owner completed the live browser checks using Vite and a local FastAPI backend backed by real PostgreSQL. M2 remains pending until T10 is accepted.

## Owner acceptance

- Task ID `763d5ac5-f7b4-4fa3-a54e-688e3cea32c2`
- Approval ID `e2e3915b7e581417480e968979e1eae207206ba0d8dab11169c875c918b02ac1`

The owner verified the persisted task list, global SSE indicator, dark and light themes and theme persistence, task creation, and navigation to the new run. The graph and timeline updated live without a refresh. The node drawer showed the assignment, expected output, tool calls, and evidence. The task displayed **Awaiting approval** and resumed automatically after API approval. All three nodes reached **Done**. The final report appeared, and Copy and Download worked. Reloading preserved the graph, timeline, and report. Returning to Tasks restored its global stream.

The initial approval command used `POST /approvals/{key}/decision` and received HTTP 404. The corrected `POST /approvals/{key}` succeeded. The configured route confirms the first command used an unsupported suffix. The owner's first report comparison via Windows PowerShell 5.1 `Invoke-RestMethod` returned `False`. Decoding the raw HTTP response as UTF-8 returned `True`. The file, stored result, and UTF-8 API response matched independently, confirming a verification-client encoding issue.

## Independent read-only verification

The historical backend and PostgreSQL container were stopped. Verification used a disposable PostgreSQL copy of the historical volume, mounted read-only at the source, with read-only transactions for all queries. The actual FastAPI GET handlers ran through an in-process ASGI transport with application startup disabled. The published report and outbox were read in place.

| Check | Evidence |
|---|---|
| Task and memory | `completed`, with `s1`, `s2`, and `s3` all `done`. Null error and empty warnings. Memory was disabled, with no memory trace events or pending memory write record. |
| Reviewer and checkpoints | 24 checkpoints. Reviewer v4 was pinned and recorded for all three reviews. Each accepted with score 1.0 on attempt 1. The paused checkpoint held a gated Writer continuation and a verified draft receipt. The final checkpoint contained the same report digest and one delivery receipt. |
| Authorization | One resolved `sensitive_tool` approval with decision `approve`, bound to Writer `s3`, `send_email`, occurrence `1:2`, and the validated arguments. Trace sequence 47 was escalated, sequences 53 and 54 recorded the request and resolution, and sequence 59 recorded the only successful delivery with `simulated: true` and the same approval ID. |
| Outbox | `outbox/db42bfc34570125dc3be83c14aa55037c89452a4672023e2d9373fe5719ef0be.json` matched the exact authorized payload bytes and the final checkpoint receipt. |
| Report | `workspace/763d5ac5-f7b4-4fa3-a54e-688e3cea32c2/report.md` matched the verified Writer draft, accepted checkpoint digest, PostgreSQL result, and UTF-8 API result byte-for-byte. SHA-256 `f6110031af22dd2b74ce594b277e2e366518ecde02b0d32aeaaf946cc3a792e8`. |
| Billing | All 13 LLM trace records were billable. They total 19,359 input tokens and 2,595 output tokens, or 21,954 total. Recomputed cost matched the task and API at USD 0.0122952. Active duration was approximately 29,796 ms. |
| Trace and SSE | All 74 trace records matched the API trace tree. The task journal recorded the approval pause, resumption, and completion in order. The task SSE handler returned 84 committed frames. Reconnecting from `e:614` returned an empty terminal suffix. |

## Visual and usability observations

The owner accepted these screenshot observations as non-blocking. Where the code or persisted data explains a label, that explanation is listed separately from the visual observation.

| Observed | Evidence or follow-up |
|---|---|
| Dark-theme React Flow zoom controls were hard to distinguish. | The exact live control contrast was not measured. Recheck foreground, background, and control states in a browser. |
| The rightmost Writer node was partly clipped in the live graph viewport. | The captured viewport and graph fit state were not independently reproduced. The observation does not establish a layout cause. |
| The Writer showed **Running** while the task showed **Awaiting approval**. | The pause checkpoint had `s3` claimed and its gated outcome pending. The task snapshot projects a claimed pending subtask as running, and the Run View displays that status while the task is paused. The presentation hides the distinction between a working node and one waiting for a decision. |
| **Review** showed **In progress** alongside **Execute — Paused**. | The stage bar uses earlier review events to show that review work has begun. The trace shows earlier reviews at sequences 22 and 39 and the Writer review after approval at sequence 66. This label does not indicate an active Writer review during the pause. |
| A terminal **Disconnected** label looked like a failure. | The terminal stream ended after its committed events. The same label can represent a stream closure or a connection failure. |
| The deliverable showed raw Markdown. | The report is intentionally rendered as text. A formatted preview is a UI refinement. |
| The sidebar displays T10 labels. | They are temporary markers for deferred destinations. |

## Final offline checks and limits

| Command | Result |
|---|---|
| `make lint` | Passed Ruff, format checks on 127 files, mypy on 62 source files, ESLint, and strict TypeScript. |
| `make test` with provider credentials cleared | 382 backend tests passed in 141.32 seconds using an isolated pytest directory. All 16 frontend tests passed in 13.92 seconds. |
| `npm.cmd --prefix frontend run build` | Production build passed. |
| `make gen-types` and `git diff --exit-code -- frontend/src/api/schema.ts` | Generation succeeded and produced no diff. |

The earlier Docker image builds and separate Nginx connectivity test with SQLite and FakeLLM remain valid. The live owner run used the local backend and Vite with PostgreSQL. A full PostgreSQL Compose deployment remains unverified. Windows PowerShell 5.1 parsed all eight single-line commands and the UTF-8 comparison passed against a mocked raw response. This closure made no provider calls or historical state changes. T08 and M1 retain the documented behavioral acceptance exception.

## Reproduce the browser checks

Run the following commands from the repository root in Windows PowerShell 5.1.

### Start the application

Use the configured free-tier LLM credentials in the backend environment and fixture tools. The demo uses live LLM calls on cache misses and simulates email delivery after approval. Run one backend for the configured PostgreSQL database.

Install dependencies if needed.

```powershell
make setup
```

For local development, start PostgreSQL and then the backend in the same terminal.

```powershell
docker compose up -d --wait postgres
```

```powershell
$env:TOOLS_MODE='fixture'; $env:EVAL_MODE='live'; $env:CACHE_DIR=Join-Path $PWD ('.cache/t09-owner-' + [guid]::NewGuid().ToString('N')); Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue; make run-backend
```

Start Vite in a second terminal. It proxies browser API requests to port 8000.

```powershell
make run-frontend
```

For the containerized app, use this command instead of the local backend and Vite startup. Set `TOOLS_MODE=fixture`, `EVAL_MODE=live` and the selected provider's credentials in the backend's ignored `.env` before starting Compose.

```powershell
make up
```

Check API connectivity through the frontend, then open Tasks.

```powershell
curl.exe --fail --silent --show-error http://127.0.0.1:5173/api/health
```

```powershell
Start-Process 'http://127.0.0.1:5173/tasks'
```

### Run the owner checks

1. On **Tasks**, check that the connection shows **Connected**. Open **New task**, choose **Cloud plan comparison**, and confirm the goal and **Use memory** setting before selecting **Create task** once.
2. Confirm that the browser opens the new run. Record the task ID from the URL. Watch for the validated plan, check that the edges match its dependencies, and observe node statuses and the Plan, Execute, Review, and Deliver stages. Watch the timeline without refreshing. A cached run can move too quickly to see every intermediate state.
3. Open a graph node or a related timeline entry. Inspect the tool name, input, output, and review verdict where recorded. Check that masking and truncation are visible where the backend supplies them. Open a node with Enter and use Escape to close the drawer. Focus should return to the trigger.
4. If the cloud demo pauses for email approval, verify that the run shows **Awaiting approval**. T09 displays the pause. The approval controls are scheduled for T10. To continue this task, use the existing [T07 approval procedure](t07-verification.md#owner-modify-and-reconnect-check) for the task ID from the UI. Begin with its helper definitions and use the existing UI task ID in place of its task submission step. Review the pending action before deciding. Submit the decision to `POST /approvals/{key}`. For an independent report-only check, submit **Rail pass recommendation**.
5. When a report is available, use **Copy** and **Download** and confirm that their text matches the published report. Reload the run URL and confirm that the graph and trace still appear. After a terminal run drains its events, **Disconnected** is expected on the Run View. Return to **Tasks** to check its separate global stream.
6. On both screens, switch between dark and light themes, reload to verify persistence, and check the layout at 1024 px and at your regular desktop width. Check visible focus, dialogs, status text, and the OS reduced-motion preference. A temporary connection loss should show **Reconnecting**, then **Connected** on recovery or **Disconnected** with a manual reconnect control after the retry budget is spent.
7. Record the task ID and any visual or usability issues in [the project log](log.md). Include the browser, viewport width, theme, expected and observed behavior, and reproduction steps.

With the local backend running, this read-only comparison explicitly decodes the API and workspace bytes as UTF-8.

```powershell
$taskId='763d5ac5-f7b4-4fa3-a54e-688e3cea32c2'; $utf8=[Text.UTF8Encoding]::new($false,$true); $response=Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8000/tasks/$taskId" -ErrorAction Stop; $task=$utf8.GetString($response.RawContentStream.ToArray()) | ConvertFrom-Json; $report=$utf8.GetString([IO.File]::ReadAllBytes((Join-Path $PWD "workspace/$taskId/report.md"))); if (-not [string]::Equals($report,$task.result,[StringComparison]::Ordinal)) { throw 'Report differs from the UTF-8 API result' }; 'Report matches the UTF-8 API result'
```
