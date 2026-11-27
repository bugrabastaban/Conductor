# T08 long-term memory verification

T08 offline verification is complete. Live owner acceptance and M1 sign-off are pending.

## Owner acceptance in Windows PowerShell 5.1

Run from the repository root. This procedure creates two new tasks under one disposable user ID. It uses fixture tools, the configured live LLM, and local MiniLM. Both goals are report-only. Stop if either task asks for approval or fails.

1. In the backend terminal, start the updated backend with a fresh cache and memory directory. The local MiniLM weights must be available in Chroma's model cache. If missing, Chroma downloads the model on its first embedding call.

```powershell
$env:TOOLS_MODE='fixture'; $env:EVAL_MODE='live'; $env:CACHE_DIR=Join-Path $PWD ('.cache/t08-live-' + [guid]::NewGuid().ToString('N')); $env:MEMORY_DIR=Join-Path $env:CACHE_DIR 'memory'; Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue; make run-backend
```

2. In a second terminal, define one test user and the commands that submit a task and flatten its recorded trace tree.

```powershell
$base='http://127.0.0.1:8000'; $memoryUser='t08-owner-' + [guid]::NewGuid().ToString('N'); function Start-T08Task($goal) { (Invoke-RestMethod -Method Post -Uri "$base/tasks" -ContentType 'application/json' -Body (@{goal=$goal;user_id=$memoryUser;use_memory=$true} | ConvertTo-Json -Compress)).id }; function Get-T08Trace($id) { $queue=New-Object System.Collections.Queue; foreach($root in (Invoke-RestMethod "$base/tasks/$id/trace").roots){$queue.Enqueue($root)}; while($queue.Count){$node=$queue.Dequeue(); $node; foreach($child in $node.children){$queue.Enqueue($child)}} }
```

3. Submit the first task and watch its event stream. The `task_finished` event can precede the extraction call and `memory_written`. Wait for the stream to close before checking the results.

```powershell
$first=Start-T08Task 'Use the fictional Silver Rail rail pass fares to write a commuter recommendation. For my recurring rail pass reports, calculate and show the break-even ride count before recommending an option. Write the report and do not send it.'; curl.exe --silent --show-error --fail -N --max-time 660 "$base/tasks/$first/events"
```

```powershell
$a=Invoke-RestMethod "$base/tasks/$first"; if($a.status -cne 'completed' -or $null -ne $a.error){throw 'First task did not complete'}; $before=@(Invoke-RestMethod "$base/memories?user_id=$memoryUser"); $learned=@($before | Where-Object task_id -ceq $first); if(-not $learned.Count -or $learned.Count -gt 3){throw 'Expected one to three lessons from the first task'}; $learned | Format-List id,user_id,task_id,kind,text,created_at; Get-T08Trace $first | Where-Object type -in 'memory_retrieved','memory_written' | ConvertTo-Json -Depth 20
```

Check that the saved items include the break-even method or reporting preference. The write event should identify the same memory IDs. The first task's initial retrieval should be empty for this new user.

4. Send a second, similar request as that user. The second goal leaves the break-even method unstated.

```powershell
$second=Start-T08Task 'Write a short rail pass recommendation for someone expecting eight monthly rides using the fictional Silver Rail fares. Write the report and do not send it.'; curl.exe --silent --show-error --fail -N --max-time 660 "$base/tasks/$second/events"
```

```powershell
$b=Invoke-RestMethod "$base/tasks/$second"; if($b.status -cne 'completed' -or $null -ne $b.error){throw 'Second task did not complete'}; $rows=@(Get-T08Trace $second); $retrieval=@($rows | Where-Object {$_.type -eq 'memory_retrieved' -and $_.status -eq 'ok'}); if($retrieval.Count -ne 1 -or -not @($retrieval[0].output.items | Where-Object {$_.task_id -ceq $first -and $_.id -in $learned.id}).Count){throw 'Did not retrieve a lesson from the first task'}; $retrieval[0].output | ConvertTo-Json -Depth 20
```

```powershell
$planning=@($rows | Where-Object {$_.type -eq 'llm_call' -and $_.agent -eq 'supervisor'}); $actualPrompt=$planning.input | ConvertTo-Json -Depth 20; if($actualPrompt -notmatch 'planner_user_message' -or $actualPrompt -notmatch 'Past experience'){throw 'Actual planning request did not show Past experience'}; $actualPrompt; $b.plan.subtasks | Format-List id,specialist,description,inputs,expected_output; $b.result
```

Compare the recorded planning message with the retrieved lesson. Check that the second plan and its result visibly apply it, for example by calculating the break-even ride count before recommending a fare, even though the second goal omits that method. Retrieval and prompt inclusion alone are insufficient evidence of plan reuse. Record both task IDs, the matching memory IDs, and the relevant second-plan step.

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
