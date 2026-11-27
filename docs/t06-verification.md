# T06 owner verification

## Acceptance record

The owner passed both T06 acceptance scenarios on the `766be1d` implementation baseline. Both tasks completed with `error=null`, one resolved `sensitive_tool` approval at level `approve_action` for `s4`, and zero pending approvals.

| Decision | Task ID | Approval ID | Owner checks |
|---|---|---|---|
| Approve | `d39c33ee-be34-418c-8296-9b94ac2d9e46` | `f8bd00f2ffcbb02ea9d14034226aa945aca1280e7cc9efab0d19b8cf6612691c` | A.1 pre-approval and A.2 approve passed |
| Reject | `a65e5698-8345-4eca-86cc-fc7469735684` | `6d55dfc823a5bc8cc22d81687456f5a66c7a77b71da9665e5a09752dfa61182c` | B.1 pre-rejection and B.2 reject passed |

- **Approve** — All four subtasks finished with no warnings. The owner confirmed the outbox artifact was absent before approval and present afterward. Fresh Gemini responses used 22,277 input and 2,942 output tokens (25,219 total), with an estimated cost of USD 0.0140381 and about 63,562 ms of active execution.
- **Reject** — `s1` through `s3` finished and `s4` was skipped. The owner confirmed the corresponding outbox artifact was absent before and after rejection. Warnings were `s4: Human rejected the email. Email was not sent.` and `13 cached LLM response(s) excluded from live usage.` Live usage was zero input and output tokens, USD 0 estimated cost, and about 313 ms of active execution. The live backend exercised the real rejection path using cached model responses. Fresh Gemini execution was demonstrated by the approve run.

Read-only PostgreSQL and artifact checks matched the owner results. The approve task has one successful simulated delivery record after resolution, bound to its task, `s4`, `send_email`, occurrence `1:1`, approval ID, and effective arguments. Its checkpoint receipt and outbox JSON agree with the approved call. The reject task has zero successful delivery records and no corresponding artifact. The checkpoint at the approval pause and the final report share the same digest for each task. Each published report matched the persisted result byte-for-byte, and the owner verified the API result.

Both reports have SHA-256 `3246197FAB56FC9D6B82C23A9D80A784B4AA1298185D7FBF06C91B26ED561BC8`. Annual costs were Boreal USD 810, Harbor USD 960, and Summit USD 1,260. The report records Supervisor v2, Researcher v2, Analyst v1, Writer v3, and Reviewer v3. It uses daily snapshots and omits the earlier faster-support claim. Explicit source URLs are absent, the email contains a summary of the report, and complete calculator coverage remains unverified.

## Manual procedure

Use the local PostgreSQL database, one backend process, fixture tools, and the existing free-tier LLM credentials. Cache misses consume provider quota. Start the backend in one PowerShell terminal at the repository root.

Submit new tasks for acceptance. New tasks use Supervisor v2, Writer v3 with typed email proposals, and Reviewer v3. Eligible paused tasks retain their original prompt versions and argument contracts. Leave historical acceptance runs and their approvals in place.

```powershell
$env:TOOLS_MODE = 'fixture'
$env:EVAL_MODE = 'live'
$env:LLM_PROVIDER = 'gemini'
$env:CACHE_DIR = Join-Path $PWD ('.cache/t06-manual-' + [guid]::NewGuid().ToString('N'))
Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue
make run-backend
```

In a second terminal at the same root, define these helpers. JSON bodies are UTF-8 files so Windows PowerShell passes their contents intact to curl.exe. The helper uses the local Python environment to classify the validated plan with the same code as the backend.

```powershell
$base = 'http://127.0.0.1:8000'
$goal = 'Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com.'
function Get-Json($route) {
    $data = curl.exe --silent --show-error --fail --max-time 10 "$base$route"
    if ($LASTEXITCODE -ne 0) { throw "GET $route failed" }
    ConvertFrom-Json -InputObject ($data -join "`n")
}
function Post-Json($route, $body) {
    $file = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($file, ($body | ConvertTo-Json -Depth 20 -Compress), (New-Object Text.UTF8Encoding($false)))
        $data = curl.exe --silent --show-error --fail -H 'Content-Type: application/json' --data-binary "@$file" "$base$route"
        if ($LASTEXITCODE -ne 0) { throw "POST $route failed" }
        ConvertFrom-Json -InputObject ($data -join "`n")
    } finally { Remove-Item -LiteralPath $file }
}
function Get-PendingApprovals($key) {
    $rows = Get-Json "/approvals?status=pending&task_id=$key"
    foreach ($row in @($rows)) {
        if ($null -ne $row) { $row }
    }
}
function Wait-Task($key, $resolvedApprovalId = '', $timeoutSeconds = 180) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $task = Get-Json "/tasks/$key"
        if ($task.status -in 'completed','failed','rejected') { return $task }
        if ($task.status -eq 'awaiting_approval') {
            $pending = @(Get-PendingApprovals $key | Where-Object { $_.id -ne $resolvedApprovalId })
            if ($pending.Count -gt 0) {
                $pending | Select-Object id,task_id,subtask_id,level,trigger,status | Out-Host
                return $task
            }
        } elseif ($task.status -notin 'queued','planning','running') {
            throw "Unexpected task status for ${key}: $($task.status)"
        }
        Start-Sleep -Seconds 1
    } while ($timer.Elapsed.TotalSeconds -lt $timeoutSeconds)
    throw "Timed out waiting for $key. Last status: $($task.status)"
}
function Get-OutboxPath($approvalId) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $digest = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($approvalId)) }
    finally { $sha.Dispose() }
    Join-Path 'workspace/outbox' (([BitConverter]::ToString($digest) -replace '-','').ToLowerInvariant() + '.json')
}
function Find-EmailApproval($key) {
    $task = Wait-Task $key
    $pending = @(Get-PendingApprovals $key)
    if ($task.status -ne 'awaiting_approval' -or $pending.Count -ne 1 -or -not $task.plan) {
        throw "Expected a validated plan and exactly one pending approval for $key"
    }
    $detail = Get-Json "/approvals/$($pending[0].id)"
    if ($detail.id -cne $pending[0].id -or $detail.task_id -cne $key -or
        $detail.status -cne 'pending' -or $detail.level -cne 'approve_action' -or
        $detail.trigger -cne 'sensitive_tool' -or $detail.proposed_action.tool -cne 'send_email') {
        throw "Unexpected approval or action for $key"
    }
    $steps = @($task.plan.subtasks | Where-Object { $_.id -ceq $detail.subtask_id })
    if ($steps.Count -ne 1) { throw 'Approval does not identify a unique planned subtask' }
    $step = $steps[0]
    $payload = @{plan=$task.plan;subtask_id=$step.id} | ConvertTo-Json -Depth 20 -Compress
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($payload))
    $classification = $encoded | & .\.venv\Scripts\python.exe -B -m conductor.graph.requirements
    if ($LASTEXITCODE -ne 0) { throw 'Approval is outside the expected split delivery assignment' }
    $scope = ConvertFrom-Json -InputObject ($classification -join "`n")
    $proposal = $detail.proposed_action.arguments
    if ($proposal.to -cne $scope.recipient -or -not $proposal.subject -or -not $proposal.body) {
        throw 'Proposed arguments are incomplete or disagree with the assignment'
    }
    $upstream = @($task.plan.subtasks | Where-Object { $_.id -ceq $scope.upstream_report_id })
    $reportState = @($task.subtasks | Where-Object { $_.id -ceq $scope.upstream_report_id -and $_.status -ceq 'done' })
    $reportPath = "workspace/$key/report.md"
    if ($upstream.Count -ne 1 -or $upstream[0].specialist -cne 'writer' -or
        @($upstream[0].inputs | ForEach-Object { $_.Trim() }) -cnotcontains 'tool:write_file' -or
        @($upstream[0].inputs | ForEach-Object { $_.Trim() }) -ccontains 'tool:send_email' -or
        $reportState.Count -ne 1 -or -not (Test-Path -LiteralPath $reportPath -PathType Leaf) -or
        [string]::IsNullOrWhiteSpace((Get-Content -Raw -LiteralPath $reportPath))) {
        throw 'Expected a completed upstream report-only Writer and its published report'
    }
    $rows = Get-Json "/approvals?task_id=$key"
    $otherDelivery = @($rows | Where-Object { $_.id -cne $detail.id -and $_.trigger -ceq 'sensitive_tool' })
    if ($otherDelivery.Count -gt 0 -or (Test-Path -LiteralPath (Get-OutboxPath $detail.id))) {
        throw 'Found another sensitive approval or an existing artifact for this delivery'
    }
    $step | Select-Object id,description,expected_output,depends_on | Format-List | Out-Host
    $proposal | Format-List | Out-Host
    $detail
}
```

**Approve run.** Inspect the proposed recipient, subject, and body locally before authorizing. The exact approval-derived file must be absent before the decision.

```powershell
$key = (Post-Json '/tasks' @{goal=$goal}).id
$approval = Find-EmailApproval $key
$file = Get-OutboxPath $approval.id
if (Test-Path -LiteralPath $file) { throw 'Premature outbox artifact' }
$reportPath = (Resolve-Path "workspace/$key/report.md").Path
$digest = (Get-FileHash -LiteralPath $reportPath -Algorithm SHA256).Hash
```

Review the displayed proposal and the published report. Run this block to approve.

```powershell
$resolved = Post-Json "/approvals/$($approval.id)" @{decision='approve'}
if ($resolved.status -ne 'resolved' -or $resolved.decision -ne 'approve') { throw 'Decision not recorded' }
$task = Wait-Task $key $approval.id
if ($task.status -ne 'completed') { throw "Inspect task $key and its approvals: $($task.status)" }
$sent = Get-Content -Raw -Encoding UTF8 -LiteralPath $file | ConvertFrom-Json
foreach ($field in 'to','subject','body') {
    if ($sent.$field -cne $approval.proposed_action.arguments.$field) { throw "Simulated email differs at $field" }
}
$report = [IO.File]::ReadAllText($reportPath)
if (-not $report.Trim() -or $report -cne $task.result -or
    (Get-FileHash -LiteralPath $reportPath -Algorithm SHA256).Hash -cne $digest) { throw 'Published report mismatch' }
$task | Select-Object id,status,warnings,totals
```

**Reject run.** Submit a separate task. Verify its own approval ID and report path. Earlier runs can have legitimate outbox files.

```powershell
$key = (Post-Json '/tasks' @{goal=$goal}).id
$approval = Find-EmailApproval $key
$file = Get-OutboxPath $approval.id
if (Test-Path -LiteralPath $file) { throw 'Premature outbox artifact' }
$reportPath = (Resolve-Path "workspace/$key/report.md").Path
$digest = (Get-FileHash -LiteralPath $reportPath -Algorithm SHA256).Hash
```

Review the displayed proposal and the published report. Run this block to reject.

```powershell
$resolved = Post-Json "/approvals/$($approval.id)" @{decision='reject';note='Owner rejected simulated delivery.'}
if ($resolved.status -ne 'resolved' -or $resolved.decision -ne 'reject') { throw 'Decision not recorded' }
$task = Wait-Task $key $approval.id
if ($task.status -ne 'completed') { throw "Inspect task $key and its approvals: $($task.status)" }
if (Test-Path -LiteralPath $file) { throw 'Rejected email produced an artifact' }
$step = $task.subtasks | Where-Object id -eq $approval.subtask_id
if ($step.status -ne 'skipped' -or -not ($task.warnings -match 'rejected the email')) { throw 'Missing skip or warning' }
$report = [IO.File]::ReadAllText($reportPath)
if (-not $report.Trim() -or $report -cne $task.result -or
    (Get-FileHash -LiteralPath $reportPath -Algorithm SHA256).Hash -cne $digest) { throw 'Published report mismatch' }
$task | Select-Object id,status,error,warnings,totals
```

Expect completion with a warning when the report was accepted and only email delivery was skipped. If the skipped step was required to produce the report or supply a dependency, inspect the failure and any previously verified partial report. If another approval appears, review its actual proposal separately. Record the task IDs, approval IDs, decisions, report checks, and outbox results. Stop the backend with Ctrl+C.

## Offline PostgreSQL restart check

The following creates an isolated local verification database and scratch workspace, leaving them available for inspection. Choose an unused positive integer suffix. For a non-default service, set `POSTGRES_HOST`, `POSTGRES_PORT`, and `POSTGRES_PASSWORD` in the shell. The script skips `.env`. All model responses are scripted and tools run in fixture mode. The crash phase deliberately terminates only its own verification process with exit code 73 after the simulated artifact and its successful trace have been committed.

```powershell
$env:PYTHONPATH = '.;tests'
$suffix = 2
foreach ($phase in 'create','pause','resolve','crash','finish') {
    & .\.venv\Scripts\python.exe tests/t06_postgres_check.py $phase $suffix
    $code = $LASTEXITCODE
    if ($phase -eq 'crash') {
        if ($code -ne 73) { throw "Expected injected process exit 73, got $code" }
    } elseif ($code -ne 0) { throw "$phase failed with exit $code" }
}
```

To check the other publication boundary, use a fresh database suffix. Exit 74 is injected after the handler returns a successful publication and immediately before the trace recorder starts its transaction. The last phase first opens an independent read-only connection and checks for one approved artifact and zero successful delivery records. It then starts recovery and checks file identity and modification time, the successful receipt, the report, and usage.

```powershell
$env:PYTHONPATH = '.;tests'
$suffix = 62
foreach ($phase in 'create','pause','resolve','crash-before-record','finish-before-record') {
    & .\.venv\Scripts\python.exe tests/t06_postgres_check.py $phase $suffix
    $code = $LASTEXITCODE
    if ($phase -eq 'crash-before-record') {
        if ($code -ne 74) { throw "Expected injected process exit 74, got $code" }
    } elseif ($code -ne 0) { throw "$phase failed with exit $code" }
}
```

For the separate report and delivery scenario, use a distinct unused suffix for each crash boundary and append `--separate-delivery` to every invocation. The scenario uses a delivery confirmation with “sent successfully” and an explicit matching recipient. It denies the report Writer's out-of-scope call before approval, modifies the designated delivery's recipient and body before resume, and verifies the exact multiline email arguments. Both finish phases check the original report digest, outbox file identity and modification time, one successful delivery record, and unchanged usage accounting.

## Offline historical regressions

`tests/fixtures/t06_live_failures.json` captures the relevant plans, decisions, and review responses from the four live failures. The fixtures use synthetic recipients and contain no live task IDs, approval IDs, or provider metadata. The tests recreate the dependency, tool, and review contexts locally. The fixture keeps the fourth run's original drafts and false rejections. A separate scripted review points out the unsupported support-speed comparison and a scripted revision corrects it before exercising approval and rejection.

Run `make test` for the Python regressions. In Windows PowerShell 5.1, run the following to parse the guide and check proposal inspection with a mocked task and approval API. It uses the actual Python classifier and includes the exact fourth-run wording.

```powershell
& ([ScriptBlock]::Create((Get-Content -Raw -Encoding UTF8 tests/t06_scope_check.ps1)))
```

The offline runs verify the Reviewer request, verdict calculation, approval binding, and report and delivery behavior. They use scripted model responses. The live run is still needed to verify Gemini's interpretation of the revised review criteria and the quality of the report it produces.
