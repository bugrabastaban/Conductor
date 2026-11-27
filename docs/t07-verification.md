# T07 trace and live events verification

## Owner acceptance

Run from the repository root in Windows PowerShell. These steps use fixture tools and the configured live provider, so cache misses use the provider's free-tier quota. Use a new task for this check.

In the backend terminal, start the existing service.

```powershell
$env:TOOLS_MODE='fixture'; $env:EVAL_MODE='live'; $env:CACHE_DIR=Join-Path $PWD ('.cache/t07-owner-' + [guid]::NewGuid().ToString('N')); Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue; make run-backend
```

In a second terminal, define the URL and goal.

```powershell
$base='http://127.0.0.1:8000'; $goal='Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com.'
```

Submit the task once. This command creates and queues it.

```powershell
$taskId=(Invoke-RestMethod -Method Post -Uri "$base/tasks" -ContentType 'application/json' -Body (@{goal=$goal} | ConvertTo-Json -Compress)).id
```

Connect promptly. Expect replay of committed events followed by new events. Check that `id:` increases within each cursor phase and that `awaiting_approval` keeps the stream open. The 20-second limit can exit with curl code 28 during an open stream. Record the last `id:` line actually received.

```powershell
curl.exe --silent --show-error --fail -N --max-time 20 "$base/tasks/$taskId/events"
```

Inspect the task, its trace, and analytics independently. Check that the task root contains nodes with their own LLM and tool children. The trace should contain the masked address `t***@example.com`.

```powershell
Invoke-RestMethod "$base/tasks/$taskId" | Select-Object id,status,error,totals
```

```powershell
$traceText=(curl.exe --silent --show-error --fail "$base/tasks/$taskId/trace") -join "`n"; if ($traceText.Contains('team@example.com')) { throw 'Raw email in trace' }; ($traceText | ConvertFrom-Json).roots | Select-Object id,seq,type,name,children
```

```powershell
Invoke-RestMethod "$base/analytics/summary" | ConvertTo-Json -Depth 10
```

If the task pauses, use the T06 guide's helpers on this existing `$taskId`. Inspect the exact proposed payload and confirm its approval-derived outbox path is absent before making an explicit decision. Keep the T06 scope, report, and artifact checks. A read of the trace or either stream leaves the approval pending. [T06 approval procedure](t06-verification.md#manual-procedure)

### Owner modify and reconnect check

Use the new task created above and load the T06 PowerShell helpers. Leave the earlier T07 task and its pending approval untouched. Record the last received SSE ID before resolving this task's approval.

```powershell
$approval = Find-EmailApproval $taskId
$file = Get-OutboxPath $approval.id
if (Test-Path -LiteralPath $file) { throw 'Premature outbox artifact' }
$reportPath = (Resolve-Path "workspace/$taskId/report.md").Path
$digest = (Get-FileHash -LiteralPath $reportPath -Algorithm SHA256).Hash
$proposed = $approval.proposed_action.arguments
$replacement = Read-Host 'Replacement body for this simulated email'
if (-not $replacement.Trim() -or $replacement -ceq $proposed.body) { throw 'Enter a different nonempty body' }
$effective = @{to=$proposed.to; subject=$proposed.subject; body=$replacement}
```

Review the effective arguments locally, then submit the replacement and check the task, exact outbox content, and unchanged report.

```powershell
$resolved = Post-Json "/approvals/$($approval.id)" @{decision='modify'; payload=$effective}
if ($resolved.status -cne 'resolved' -or $resolved.decision -cne 'modify') { throw 'Decision not recorded' }
$task = Wait-Task $taskId $approval.id
if ($task.status -cne 'completed' -or $null -ne $task.error -or @($task.subtasks | Where-Object status -ne 'done').Count) { throw 'Expected successful completion of every subtask' }
$rows = @(Get-Json "/approvals?task_id=$taskId" | Where-Object trigger -eq 'sensitive_tool')
if ($rows.Count -ne 1 -or $rows[0].id -cne $approval.id) { throw 'Unexpected delivery approval count' }
$outbox = Get-Content -Raw -Encoding UTF8 -LiteralPath $file | ConvertFrom-Json
foreach ($field in 'to','subject','body') {
    if ($outbox.$field -cne $effective[$field]) { throw "Simulated delivery differs at $field" }
}
$report = [IO.File]::ReadAllText($reportPath)
if ($report -cne $task.result -or (Get-FileHash -LiteralPath $reportPath -Algorithm SHA256).Hash -cne $digest) { throw 'Published report mismatch' }
$task | Select-Object id,status,error,totals
```

Set `$last` to the last ID from the task stream before reconnecting. Watch the suffix and verify that the cursor event itself does not repeat. For a task still awaiting approval, a quiet suffix is expected until the owner acts.

```powershell
$last=Read-Host 'Last SSE id from this task stream'
```

```powershell
curl.exe --silent --show-error --fail -N --max-time 20 -H "Last-Event-ID: $last" "$base/tasks/$taskId/events"
```

For the completed modify run, check that the suffix includes the resolved approval followed by one successful `send_email` trace carrying that approval ID and a final `completed` status. Journal IDs can skip unused positions. The trace and stream should omit the raw recipient and replacement body.

Check the global stream. It projects status and approval summaries and remains open. Record its own cursor separately for global reconnections. The global stream exposes neither trace content nor proposal arguments.

```powershell
curl.exe --silent --show-error --fail -N --max-time 10 "$base/events"
```

## API contracts and replay

| Endpoint | Response |
|---|---|
| `GET /tasks/{id}/trace` | `{task_id, roots}`. Each root is a full trace event with a recursive `children` array. Siblings are ordered by task `seq`. Unknown tasks return 404. |
| `GET /tasks/{id}/events` | `text/event-stream` with `trace`, `status`, and `approval` frames. Unknown tasks return 404. |
| `GET /events` | `text/event-stream` with `status` and `approval` frames for all journaled tasks. |
| `GET /analytics/summary` | Recorded task, cost, tool, approval, and review aggregates. Optional timezone-aware `from` and `to` form a half-open task creation window `[from,to)`. |

A `trace` frame contains the sanitized trace event. A `status` frame contains `task_id` and `status`. An `approval` frame contains `id`, `task_id`, `subtask_id`, `trigger`, `level`, `event_type`, `status`, and `decision`. The `event_type` is `approval_requested` or `approval_resolved`. A budget notification is resolved immediately and emits both events. The corresponding task trace includes the underlying approval records.

With no cursor, task SSE replays pre-journal trace rows first with IDs `h:<seq>:0`, plus `h:<seq>:1` for historical approval summaries. It then reads committed journal rows with IDs `e:<cursor>`. Global SSE starts at the beginning of the journal. It carries T07 status history and approval projections, so older task timelines are available through their task endpoints. The service leaves historical trace rows as recorded and exposes re-sanitized copies. A historical trace without a task root appears as a forest.

Send the last received ID as `Last-Event-ID` on the same endpoint. The cursor is exclusive. Journal IDs can skip positions that belong to other streams or unused positions left by deduplication. The stream reads the same database cursor before and after catching up. A transaction-held counter makes journal cursor allocation match commit visibility and avoids a later transaction becoming visible ahead of an earlier cursor. Requests fetch short pages and release the session before yielding. Active task streams drain and close after terminal completion, failure, or rejection. Awaiting approval and global streams stay open. Idle streams poll four times a second and emit a keep-alive comment after about 15 seconds of idle polling.

The trace, event cursor, and status or approval transition are persisted in the applicable transaction. Node start and finish are separate events so streaming consumers can see work begin and later receive its measured duration. LLM and tool calls have the parent of their own graph branch. Tool retries, resumed invocations, and separately billed provider requests keep their relevant identities. The schema adds `event_cursor` and `task_events` through startup table creation. Existing trace, task, approval, and checkpoint tables retain their shape.

## Accounting and analytics

- Model-specific input and output prices come from the project's [T01 pricing record](t01-verification.md) and `conductor/config/pricing.json`. Costs are notional USD at those configured rates. Unknown models have zero cost and a sanitized warning event.
- Live provider counts take precedence, including explicit zeroes. Missing counts on returned content use the ceiling of UTF-8 bytes divided by four. Input uses the JSON representation of the messages and tools, and output uses response text or serialized tool calls. This heuristic is deterministic and model-agnostic. It omits provider-specific overhead and tokenization. Calls with estimated counts have `meta.tokens_estimated=true`. Failed provider requests without usage produce no invented charge. A structured response can have partial usage if a count and the associated content are both unavailable.
- Cached responses preserve their original cache data and contribute zero live tokens, cost, and latency. Billable LLM leaf rows supply recorded costs once, while node durations and tool rows supply context. Replaying a cached logical call retains any previously recorded live charge. A genuine new provider response on a cache miss is recorded separately.
- The task cohort includes all tasks created in the specified UTC interval. Success rate is completed divided by terminal tasks. Mean active duration and p50/p95 use terminal tasks only. Percentiles use linear interpolation at index `(n - 1) × percentile` in sorted durations.
- Mean cost is across the entire cohort. New task costs use the live LLM ledger. Historical task costs use the stored totals. Cost by agent and model uses observed live LLM rows, with any unsupported attribution shown as unattributed USD. Live latency excludes cached responses and unsuccessful HTTP attempts without usage.
- Tool counts include all recorded invocations. Tool failure rate is error divided by error plus success for each tool. Escalated gate attempts are visible in counts and excluded from that denominator. Overall escalation rate counts tasks with at least one blocking approval divided by cohort size. Per-trigger rates use distinct tasks for each trigger, including budget notifications. Mean human wait uses resolved blocking approvals. Review reject rate uses recorded verdicts. Empty denominators produce `null`. Sample counts and trace-root coverage are reported. Historical incomplete traces contribute available evidence only.

Trace sanitization works on copies. It masks configured keys, recognized secret formats, authorization and sensitive fields, and email addresses. It parses serialized JSON where possible and suppresses sensitive fields in malformed payloads. Email bodies in tool and serialized arguments are masked entirely. Input and output previews are independently capped at 4,000 JSON characters and include `truncated: true` when shortened. The existing approval API keeps its exact authorized payload contract.

## Isolated offline PostgreSQL check

Use an isolated local PostgreSQL service and an unused numerical suffix. For a non-default service, set `POSTGRES_HOST`, `POSTGRES_PORT`, and `POSTGRES_PASSWORD` in the shell. The script skips `.env`. The first phase creates a scratch database with the old schema and a synthetic historical trace row. The next two phases use fresh application processes to verify additive startup, committed reads during concurrent writes, and task and global cursors across a `modify` approval. They check the exact effective outbox payload and receipt, the unchanged report digest, redaction, and the exclusive SSE suffix across a deduplicated approval barrier. FakeLLM and fixture tools supply all responses.

```powershell
$env:PYTHONPATH='.;tests'; $suffix=85; foreach($phase in 'seed','pause','resume') { & .\.venv\Scripts\python.exe -B tests/t07_postgres_check.py $phase $suffix; if($LASTEXITCODE -ne 0) { throw "$phase failed with exit $LASTEXITCODE" } }
```

The T06 recovery checks remain available for both simulated outbox publication boundaries. [T06 PostgreSQL commands](t06-verification.md#offline-postgresql-restart-check)
