# T08 long-term memory verification

T08 offline verification is complete. Live owner acceptance and M1 sign-off are pending.

## Owner acceptance in Windows PowerShell 5.1

Run from the repository root against the backend with Reviewer v4. Use fixture tools, the configured live LLM, local MiniLM, and a fresh isolated user. Both tasks are report-only.

### Start an isolated run

In the backend terminal, start the updated backend with fresh cache and memory directories. Chroma uses its local MiniLM model cache and downloads the weights on the first embedding call if they are missing.

```powershell
$env:TOOLS_MODE='fixture'; $env:EVAL_MODE='live'; $env:CACHE_DIR=Join-Path $PWD ('.cache/t08-live-' + [guid]::NewGuid().ToString('N')); $env:MEMORY_DIR=Join-Path $env:CACHE_DIR 'memory'; Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue; make run-backend
```

In a second terminal, define one user for both tasks and load the following helpers. The list helper handles direct JSON arrays and responses wrapped in a value property.

```powershell
$base='http://127.0.0.1:8000'; $memoryUser='t08-owner-' + [guid]::NewGuid().ToString('N'); function Start-T08Task($goal) { (Invoke-RestMethod -Method Post -Uri "$base/tasks" -ContentType 'application/json' -Body (@{goal=$goal;user_id=$memoryUser;use_memory=$true} | ConvertTo-Json -Compress) -ErrorAction Stop).id }; function Get-T08List($path) { $body=Invoke-RestMethod "$base$path" -ErrorAction Stop; if ($null -ne $body -and $body -isnot [array] -and $body.PSObject.Properties['value']) { $body=$body.value }; foreach ($entry in @($body)) { if ($null -ne $entry) { $entry } } }; function Get-T08Trace($id) { $queue=New-Object System.Collections.Queue; foreach($root in (Invoke-RestMethod "$base/tasks/$id/trace" -ErrorAction Stop).roots){$queue.Enqueue($root)}; while($queue.Count){$node=$queue.Dequeue(); $node; foreach($child in $node.children){$queue.Enqueue($child)}} }
```

Define the completion, accounting, publication, and delivery checks used for both tasks.

```powershell
function Assert-T08Run($task, $rows) { if ($task.status -cne 'completed' -or $null -ne $task.error -or @($task.subtasks | Where-Object status -ne 'done').Count) { throw 'Task or subtask did not complete' }; $report=Join-Path $PWD "workspace/$($task.id)/report.md"; if ([string]::IsNullOrWhiteSpace($task.result) -or [IO.File]::ReadAllText($report) -cne $task.result) { throw 'Published report differs from task result' }; $approvals=@(Get-T08List "/approvals?task_id=$($task.id)"); if (@($approvals | Where-Object { $_.status -eq 'pending' -or $_.trigger -eq 'sensitive_tool' }).Count -or @($rows | Where-Object { $_.type -eq 'tool_call' -and $_.name -eq 'send_email' -and $_.status -eq 'ok' }).Count) { throw 'Unexpected approval or successful delivery' }; $reviews=@($rows | Where-Object type -eq 'review'); if (-not $reviews.Count -or @($reviews | Where-Object prompt_version -ne 'v4').Count) { throw 'Expected Reviewer v4' }; $billed=@($rows | Where-Object { $_.type -eq 'llm_call' -and $_.meta.billable -eq $true }); if (-not @($billed | Where-Object agent -eq 'memory').Count) { throw 'Missing live extraction accounting' }; $i=($billed | Measure-Object -Property tokens_in -Sum).Sum; $o=($billed | Measure-Object -Property tokens_out -Sum).Sum; $c=($billed | Measure-Object -Property cost_usd -Sum).Sum; if ($task.totals.tokens_in -ne $i -or $task.totals.tokens_out -ne $o -or [math]::Abs($task.totals.cost_usd-$c) -gt 0.000000001) { throw 'Task usage differs from billable trace rows' }; $task.totals }
```

### First task and stored lesson

Submit the first task, then let its SSE stream close. Extraction can finish after the completed status. Stop if the stream fails or a blocking approval appears.

```powershell
$first=Start-T08Task 'Use the fictional Silver Rail rail pass fares to write a commuter recommendation. For my recurring rail pass reports, calculate and show the break-even ride count before recommending an option. Write the report and do not send it.'; curl.exe --silent --show-error --fail -N --max-time 660 "$base/tasks/$first/events"; if ($LASTEXITCODE -ne 0) { throw 'First task SSE did not close successfully' }
```

Check the first task's result, its Chroma-backed memory list, and its trace. The persisted item IDs must match the write event. Inspect the stored lesson for the break-even method or reporting preference. Compare any break-even values claimed in the first report with the successful calculator expressions and results before using that lesson.

```powershell
$a=Invoke-RestMethod "$base/tasks/$first" -ErrorAction Stop; $firstRows=@(Get-T08Trace $first); Assert-T08Run $a $firstRows; $learned=@(Get-T08List "/memories?user_id=$memoryUser" | Where-Object { $_.user_id -ceq $memoryUser -and $_.task_id -ceq $first }); $initial=@($firstRows | Where-Object type -eq 'memory_retrieved'); $saved=@($firstRows | Where-Object { $_.type -eq 'memory_written' -and $_.status -eq 'ok' }); if ($initial.Count -ne 1 -or $initial[0].status -ne 'ok' -or $initial[0].output.count -ne 0 -or $learned.Count -lt 1 -or $learned.Count -gt 3 -or $saved.Count -ne 1 -or $saved[0].output.count -ne $learned.Count) { throw 'Expected empty initial retrieval and one to three persisted lessons' }; if (Compare-Object -ReferenceObject @($learned.id) -DifferenceObject @($saved[0].output.ids)) { throw 'Persisted lesson IDs differ from the write event' }; $learned | Format-List id,user_id,task_id,kind,text,created_at; $firstRows | Where-Object { $_.type -eq 'tool_call' -and $_.name -eq 'calculator' -and $_.status -eq 'ok' } | Select-Object seq,input,output | ConvertTo-Json -Depth 10; $a.result
```

### Second task and visible reuse

Submit the original follow-up goal with the same user. Its goal leaves the break-even method unstated.

```powershell
$second=Start-T08Task 'Write a short rail pass recommendation for someone expecting eight monthly rides using the fictional Silver Rail fares. Write the report and do not send it.'; curl.exe --silent --show-error --fail -N --max-time 660 "$base/tasks/$second/events"; if ($LASTEXITCODE -ne 0) { throw 'Second task SSE did not close successfully' }
```

Check that the second task retrieved at least one of the first task's stored lessons. Read the actual recorded Supervisor input, including any bounded preview, and match its untrusted Past experience text to the retrieved lesson. Inspect both description and expected_output in the plan and identify the subtask that explicitly adopts the method.

```powershell
$b=Invoke-RestMethod "$base/tasks/$second" -ErrorAction Stop; $rows=@(Get-T08Trace $second); Assert-T08Run $b $rows; $retrieval=@($rows | Where-Object { $_.type -eq 'memory_retrieved' -and $_.status -eq 'ok' }); if ($retrieval.Count -ne 1 -or -not @($retrieval[0].output.items | Where-Object { $_.task_id -ceq $first -and $_.id -cin $learned.id }).Count) { throw 'Did not retrieve a persisted lesson from the first task' }; $actualPrompt=($rows | Where-Object { $_.type -eq 'llm_call' -and $_.agent -eq 'supervisor' } | Sort-Object seq | Select-Object -ExpandProperty input) | ConvertTo-Json -Depth 20; if ($actualPrompt -notmatch 'planner_user_message' -or $actualPrompt -notmatch 'Past experience') { throw 'Recorded planning request lacks Past experience' }; $retrieval[0].output | ConvertTo-Json -Depth 20; $actualPrompt; $b.plan.subtasks | Format-List id,specialist,description,expected_output,depends_on
```

Inspect the successful calculator calls and reviews together with the published report. Match calculator expressions and results to the analysis accepted for the relevant subtask and attempt. For the supplied fares, eight single rides cost USD 25.60. Dividing USD 28 and USD 76 by USD 3.20 gives pairwise break-even values of 8.75 and 23.75 rides, so those passes first beat single fares at 9 and 24 whole rides respectively. Equivalent traced arithmetic is valid. Confirm that the second report actually shows the planned break-even analysis and recommends single tickets for eight rides. An initial complete answer can pass on its first review. If the run revises an incomplete answer, check that a corrected analysis was accepted before the Writer used it.

```powershell
$rows | Where-Object { ($_.type -eq 'tool_call' -and $_.name -eq 'calculator' -and $_.status -eq 'ok') -or $_.type -eq 'review' } | Sort-Object seq | Select-Object seq,type,name,prompt_version,meta,input,output | ConvertTo-Json -Depth 20; $b.result
```

Record both task IDs, the retrieved memory IDs, the matching planner text and plan step, the calculator evidence, and the relevant report passage. All checks are required for acceptance.

## Historical findings for T12

- The first acceptance report (task 05492b53-45fc-4fa4-af1e-c971b9215253) showed both break-even values. Its calculator trace verified only USD 28 divided by USD 3.20. The approach memory slightly overstated the calculator's role in determining both points.
- The second acceptance task (b15e576c-b934-40db-ab3f-a6a854c42c06) retrieved both lessons and included break-even analysis in the Analyst's expected output. The Analyst compared fares only, and Reviewer v3 accepted the incomplete result. The report correctly recommended single fares for eight rides and omitted break-even analysis. The subsequent extraction recorded the fare comparison without claiming the analysis occurred.
- Offline FakeLLM tests cover revision and first-pass acceptance with Reviewer v4 instructions in the actual request. The scripted verdicts verify graph routing and publication. Live model judgment still needs the owner run.

## Behavior and configuration

- The T00 model is Chroma's CPU ONNX `all-MiniLM-L6-v2` with 384 dimensions. Chroma persists records and vectors under `MEMORY_DIR` (default `.cache/memory`). Compose mounts a persistent volume at that default path. Collections receive explicit vectors from the embedding provider. [Chroma embedding functions](https://docs.trychroma.com/docs/embeddings/embedding-functions) [Persistent clients](https://docs.trychroma.com/docs/run-chroma/clients)
- Retrieval filters by exact `user_id` inside the vector query, then admits results with cosine similarity `1 - distance > MEMORY_MIN_RELEVANCE`. The default threshold is 0.30 and `MEMORY_TOP_K` defaults to 3. The threshold is provisional pending T12 evaluation. A user with no stored lessons needs no query embedding. `GET /memories?q=...` uses a case-insensitive text substring filter. [Chroma collection distance](https://docs.trychroma.com/docs/collections/configure) [Query filters](https://docs.trychroma.com/docs/querying-collections/query-and-get)
- On successful delivery, SQL commits the completed task and a pending extraction record together. The bounded memory step then stages the validated, masked batch before the Chroma write. Stable IDs derived from the task and item position make a replay idempotent. After extraction the billing ledger updates the completed task's totals, and the SSE stream drains the memory events before closing. Retrieval failure continues with empty context. Extraction or embedding failure records a warning and preserves the completed task and verified report. Task status can become `completed` before the optional memory work finishes.
- `ENV=dev` enables reset. The service waits for active workers and serializes submissions, approval resolutions, and memory management with reset. Reset clears Chroma and the app's SQL data and checkpoint rows. It preserves workspace artifacts and the SSE high-water mark. Chroma and SQL have independent transactions. An I/O failure between them can leave a partial reset that requires retry. Use reset only with disposable resources.

## Offline PostgreSQL process check

Point the shell at a **separate disposable loopback PostgreSQL service on a non-default port** using `POSTGRES_HOST`, `POSTGRES_PORT`, and `POSTGRES_PASSWORD`. This script uses a fresh scratch database name and directory from a numerical suffix. It uses FakeLLM and fake embeddings. The forced exit immediately after Chroma publication is expected to return 75.

```powershell
$env:PYTHONPATH='.;tests'; $suffix=109; foreach($phase in 'create','write-crash','recover'){& .\.venv\Scripts\python.exe -B tests/t08_postgres_check.py $phase $suffix; $expected=0; if($phase -eq 'write-crash'){$expected=75}; if($LASTEXITCODE -ne $expected){throw "$phase returned $LASTEXITCODE, expected $expected"}}
```
