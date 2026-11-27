# T07 trace and live events verification

## Acceptance record

**T07 passed owner acceptance on 2026-11-27 and is closed.** The owner observed the task's live SSE stream using `curl -N` and passed checks E.1–E.6, including the modified outbox arguments, completion evidence checker, report/API result equality, approval count, trace relationships, billing, redaction, terminal replay, and basic analytics consistency.

| Evidence | Observed result |
|---|---|
| Task | `6892a7a7-1777-414f-8ef3-db6263f2fdfb`. Completed with all three subtasks done, an empty warning list, and `error=null`. |
| Plan and review | Confidence 0.95. Combined Writer `s3`, attempt 1, delivery occurrence `1:2`. Writer review 1.0, accept. |
| Approval and outbox | `395478c3a9c293ba729f348782c13cb7810b9432210449e087f8d7be6df70b84`. One resolved sensitive approval with decision `modify`, one successful authorized simulated delivery, and no additional approval or automatic retry. |
| Report SHA-256 | `b9b21d8ff01f72f22ce6be8c6478a0b77ffd201d8bd5927e435d321606c077f6`. This matches the pre-approval draft receipt, retained draft, final checkpoint, and published report. The published text equals the stored result and the owner-checked API result. |
| Usage | 13 billable LLM calls, 18,632 input and 2,319 output tokens (20,951 total), USD 0.0113871 notional cost, and approximately 29,203 ms active duration. |
| Trace and SSE | 74 nodes in one trace tree with continuous sequences and valid parent relationships. The task journal includes 84 frames. The owner reconnected after `e:259` and received no further events, with curl exit 0. |
| Analytics snapshot | 15 tasks: 6 completed, 3 failed, and 6 awaiting approval. Nine terminal tasks yielded a success rate of 6/9 (66.7%). |

Independent verification used read-only PostgreSQL sessions and artifact reads. Paused checkpoint step 14 bound the draft receipt to the exact proposal. In the persisted trace the successful draft write (sequence 45) preceded the gate (47) and delivery (59). The final checkpoint and approval authorized the exact effective arguments in the single approval-derived outbox artifact. The closure check reconciled task totals against the billable LLM trace rows and found no raw email address, full modified body, or configured provider key in the trace or SSE payloads. Reading SSE from the stored journal returned 22 frames strictly after `e:236` and zero after `e:259`. Global SSE returned the pending and resolved approval summaries and the completed status. The analytics counts independently matched the owner's snapshot.

The closure passed `make lint` and all 362 offline tests with provider credentials cleared (81.11 seconds). Existing deterministic tests cover branch-local trace parents, replay and cursor ordering, global summaries, cost and token estimates, masking and truncation, and seeded analytics. Together with the owner-observed live stream, these checks satisfy the T07 acceptance requirements. [T07 in TASKS.md](TASKS.md#t07-trace-cost-and-live-events)

### Limitations

- The live model wrote the report before proposing delivery. The offline regressions cover refusal and recovery when the proposal comes first.
- The published report omits explicit source URLs. The Writer's Finish description claims more detail than appears in the approved modified email summary. The receipt establishes delivery of the exact authorized summary.
- `e:237` is absent from the global journal. The stored approval-wait node starts once at `e:228` and finishes after resumption at `e:238` using that same parent. This matches the regression where the recorder reserves a cursor before deduplicating a repeated node-start write. The discarded operation has no journal row, so its exact identity cannot be established from stored data. Trace sequences remain continuous.
- Analytics includes historical failures and pending approvals. The 6/9 rate describes that cohort and cannot establish current-version reliability.
- Draft verification and the exclusive outbox rename operate on separate filesystem objects. An external process with workspace write access can still change the draft between the final verification and publication.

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

### Owner modify and reconnect check

Use the new task created above. Load the T06 PowerShell helpers into the same terminal. This reads their definitions from the guide. [T06 approval procedure](t06-verification.md#manual-procedure)

```powershell
$helpers = @([regex]::Matches((Get-Content -Raw -Encoding UTF8 docs/t06-verification.md), '(?ms)^\x60{3}powershell\r?\n(.*?)^\x60{3}\r?$') | Where-Object { $_.Groups[1].Value -match '(?m)^function Find-EmailApproval\(' }); if ($helpers.Count -ne 1) { throw 'Could not identify the T06 helper block' }; . ([ScriptBlock]::Create($helpers[0].Groups[1].Value))
```

Wait for the new task's first blocking approval. A separate delivery Writer needs its upstream Writer's accepted, published report. A combined Writer needs its own verified private draft at this attempt. The read-only PostgreSQL helper checks the checkpoint, exact pending proposal and occurrence, draft or publication digest, and absence of a delivery artifact. It prints the plan shape, report subtask, attempt, and SHA-256. Run it in the backend's environment and workspace. Review the proposed subject and body locally before modifying the delivery.

```powershell
$task = Wait-Task $taskId; $pending = @(Get-PendingApprovals $taskId); if ($task.status -cne 'awaiting_approval' -or $pending.Count -ne 1) { throw 'Expected one pending approval' }; $approval = Get-Json "/approvals/$($pending[0].id)"; if ($approval.task_id -cne $taskId -or $approval.proposed_action.tool -cne 'send_email' -or $approval.proposed_action.arguments.to -cne 'team@example.com' -or $approval.status -cne 'pending') { throw 'Unexpected proposal for the requested task and recipient' }; $env:PYTHONPATH='.'; $proofJson = & .\.venv\Scripts\python.exe -B tests/t07_check_report.py pause $taskId $approval.id; if ($LASTEXITCODE -ne 0) { throw 'Pre-approval evidence check failed' }; $proof = $proofJson | ConvertFrom-Json; $proof | Format-List; $file = Get-OutboxPath $approval.id; $reportPath = Join-Path $PWD "workspace/$taskId/report.md"; $approval.proposed_action.arguments | Format-List
```

Record the last ID you received from this task's stream before resolving the approval. You can reconnect before the decision to catch up. A task awaiting approval keeps its stream open during idle periods.

```powershell
$last = Read-Host 'Last SSE id from this task stream'; if ($last -cnotmatch '^(e:[0-9]+|h:[0-9]+:[01])$') { throw 'Enter only the SSE ID, such as e:57' }
```

Enter a replacement body and review the effective arguments locally.

```powershell
$proposed = $approval.proposed_action.arguments; $replacement = Read-Host 'Replacement body for this simulated email'; if (-not $replacement.Trim() -or $replacement -ceq $proposed.body) { throw 'Enter a different nonempty body' }; $effective = @{to=$proposed.to; subject=$proposed.subject; body=$replacement}; $effective | Format-List
```

Submit the replacement once and verify task completion and the delivery approval count.

```powershell
$resolved = Post-Json "/approvals/$($approval.id)" @{decision='modify'; payload=$effective}; if ($resolved.status -cne 'resolved' -or $resolved.decision -cne 'modify') { throw 'Decision not recorded' }; $task = Wait-Task $taskId $approval.id; if ($task.status -cne 'completed' -or $null -ne $task.error -or @($task.subtasks | Where-Object status -ne 'done').Count) { throw 'Expected successful completion of every subtask' }; $rows = @(Get-Json "/approvals?task_id=$taskId" | Where-Object trigger -eq 'sensitive_tool'); if ($rows.Count -ne 1 -or $rows[0].id -cne $approval.id) { throw 'Unexpected delivery approval count' }; $task | Select-Object id,status,error,totals
```

Compare every effective argument, the approved occurrence, the successful delivery count, the published report, its review receipt, and the billable LLM totals. A separate delivery must preserve its accepted upstream report. For a combined Writer, review can lead to a revised report. The simulated email receipt proves the exact authorized arguments at delivery time. A later revision has its own publication digest and does not require another delivery.

```powershell
$outbox = Get-Content -Raw -Encoding UTF8 -LiteralPath $file -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop; foreach ($field in 'to','subject','body') { if ($outbox.$field -cne $effective[$field]) { throw "Simulated delivery differs at $field" } }; $finalJson = & .\.venv\Scripts\python.exe -B tests/t07_check_report.py complete $taskId $approval.id; if ($LASTEXITCODE -ne 0) { throw 'Completion evidence check failed' }; $final = $finalJson | ConvertFrom-Json; if ($final.shape -cne $proof.shape -or ($proof.shape -ceq 'separate' -and $proof.sha256 -cne $final.sha256) -or [IO.File]::ReadAllText($reportPath) -cne $task.result) { throw 'Published report mismatch' }; $final | Format-List
```

Check the completed task's trace tree. Each child must point to its own parent and follow that parent in sequence. The trace must contain exactly one successful delivery for this approval.

```powershell
$tree = Get-Json "/tasks/$taskId/trace"; $roots = @($tree.roots); if ($roots.Count -ne 1 -or $null -ne $roots[0].parent_id) { throw 'Expected one task root' }; $seen = @{}; $queue = New-Object System.Collections.Queue; $queue.Enqueue($roots[0]); while ($queue.Count) { $node = $queue.Dequeue(); if ($seen.ContainsKey($node.id) -or $node.task_id -cne $taskId) { throw 'Duplicate or unrelated trace node' }; $seen[$node.id] = $node; foreach ($child in $node.children) { if ($child.parent_id -cne $node.id -or $child.seq -le $node.seq) { throw 'Broken trace relationship' }; $queue.Enqueue($child) } }; $sent = @($seen.Values | Where-Object { $_.type -ceq 'tool_call' -and $_.name -ceq 'send_email' -and $_.status -ceq 'ok' }); if ($sent.Count -ne 1 -or $sent[0].meta.approval_id -cne $approval.id) { throw 'Unexpected delivery trace' }
```

Reconnect with the recorded ID and verify that the cursor event itself does not repeat.

```powershell
curl.exe --silent --show-error --fail -N --max-time 20 -H "Last-Event-ID: $last" "$base/tasks/$taskId/events"
```

For the completed modify run, verify that the recorded cursor is absent and each subsequent journal ID increases. Check that the suffix includes the resolved approval followed by one successful `send_email` trace carrying that approval ID and a final `completed` status. Journal IDs can skip unused positions. The trace and stream should omit the raw recipient and replacement body.

Check the global stream. It projects status and approval summaries and remains open. Check that this task has pending and resolved approval summaries and its completed status. Record the global cursor separately for global reconnections. The global stream exposes neither trace content nor proposal arguments.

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
