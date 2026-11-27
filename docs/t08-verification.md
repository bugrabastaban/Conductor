# T08 long-term memory verification

**T08 is technically accepted and closed with an explicit owner-approved behavioral exception.** The backend scope of M1 is complete under that exception. The original manual criterion requiring the second task to visibly apply a retrieved lesson did not pass, so this is a qualified M1 closure.

## Final owner verification

Read-only verification of the two 2026-11-27 runs used PostgreSQL task and trace records, LangGraph checkpoints, immutable read-only SQLite access to the Chroma store, the existing task API, and the published Markdown files. Both tasks used the isolated user `t08-v4-owner-1bbcabb3bdbe48f1857944c943f1905b`.

| Evidence | First task | Second task |
|---|---|---|
| Task ID | `871f91de-6541-4309-84e7-b6d4460c7e6d` | `6f0ee2a2-cedc-4e1a-94d6-4fc346450586` |
| Completion and review | Completed, all three subtasks done on attempt 1, no warnings or error. All three Reviewer v4 verdicts accepted at 1.0. | Completed, all three subtasks done on attempt 1, no warnings or error. All three Reviewer v4 verdicts accepted at 1.0. |
| Retrieval and planner | Trace 5 returned zero items. The Supervisor v2 request at trace 8 had no Past experience block. | Trace 5 returned both first-task memories. The Supervisor v2 request at trace 8 contained their exact kind and text inside the untrusted Past experience block. |
| Extraction and persistence | The v1 extraction call at trace 63 returned two items. The write event at trace 64 and Chroma contained the same two IDs. | The v1 extraction call at trace 61 returned two items. The write event at trace 62 and Chroma contained the same two IDs. |
| Billable tokens and cost | 12 calls, 12,557 input and 2,208 output tokens, USD 0.0092871. Extraction included 732 input and 80 output tokens, USD 0.0004196. | 11 calls, 9,806 input and 1,756 output tokens, USD 0.0073318. Extraction included 418 input and 109 output tokens, USD 0.0003979. |
| Published report SHA-256 | `f0294379bccb427743bfb137851ae7eaf3a90bc928c1d416e980f5ed401718fb` | `ca0664a360a81a8a2d3b1e91a4f11adfa7e9e2c8176635c14ec8f2bfe61978fb` |

The two first-task memory IDs were `0c69197425ab4faadf498f494ef5325bf42da4af1e335b646c86aca93b3dd3f1` and `ab557527f805f52caba5a7bb1166a5b95cab85c73dd19171bcccae483ad2742c`. Both matched the retrieval trace and the second checkpoint. The second task wrote `8447728a7f6abffa5fdbbab32b73560090fbd47f5618f213f6207e78462a34e3` and `ef5dc392cd0e61890acba35b68f57628a548b7bde5ee60fb4dcbcecb1a64ce16`. All four Chroma records matched their extraction text, task IDs, and exact user ID. The live pair verifies same-user provenance and retrieval. The offline suite covers exclusion of other users.

Both report files matched the checkpoint result, stored result, and HTTP 200 task API response. The report digests matched their checkpointed write receipts. Task usage reconciled to the billable trace rows and configured model prices, including both extractions. Neither task had an approval record, a `send_email` invocation, or a delivery receipt.

### Behavioral findings for T12

- **Calculator grounding and mathematical consistency.** In the first run the Analyst called the calculator for `76 / 3.20 = 23.75` (trace 31) and `28 / 3.20 = 8.75` (trace 33). Both are correct pairwise comparisons with single fares. The report also used USD 2.80 per pass ride and `76 / 2.80 ≈ 27.14` without corresponding calculator observations. A 10-ride pass is sold in blocks, so an amortized price per ride cannot identify the cheapest combination. For 24 rides within the passes' validity period, two 10-ride passes plus four singles cost `2 × 28 + 4 × 3.20 = USD 68.80`, below the USD 76 unlimited pass the report recommended from 24 rides. The report also gave a separate threshold of 28 rides. Reviewer v4 accepted both Analyst and Writer outputs at 1.0, passing grounding and consistency despite these gaps.
- **Extraction fidelity.** The first summary accurately describes the request. Its approach memory credits the tools with deriving clear cost-effective thresholds and omits the unsupported calculations and flawed recommendation. The second summary accurately describes the fare comparison. Its approach memory describes calculating exact costs for all options, although the calculator derived only the single-fare total and the two pass prices came from source evidence. Neither second-task item claims that break-even work occurred.
- **Supervisor memory adoption.** The second plan's Analyst description and expected output covered the cost comparison for eight rides. Neither that subtask nor the Writer assignment adopted the retrieved break-even method. The Analyst called the calculator for `8 * 3.20 = 25.60` (trace 31), and the final report correctly recommended single tickets at USD 25.60 over the USD 28 and USD 76 passes. The report omitted break-even analysis. Reviewer v4 accepted the narrower assigned work. The second run therefore did not demonstrate the required behavioral reuse.

This pair supplies examples for T12 evaluation of adoption, extraction fidelity, grounding, consistency, and Reviewer effectiveness. The two runs do not establish whether memory improves task quality. That requires a controlled comparison.

### Closure checks

`make lint` passed Ruff, formatting on 126 files, and mypy on 62 source files. `make test` passed all 382 offline tests in 106.29 seconds with Gemini, Groq, and Tavily credentials cleared and an isolated pytest temporary directory. Historical records and artifacts were inspected through read-only operations.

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
- Offline FakeLLM tests cover revision and first-pass acceptance with Reviewer v4 instructions in the actual request. The scripted verdicts verify graph routing and publication. The latest live observations are recorded in the final verification above.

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
