# T06 owner verification

Use the local PostgreSQL database, one backend process, fixture tools, and the existing free-tier LLM credentials. Each run consumes provider quota. Start the backend in one PowerShell terminal at the repository root.

Submit new tasks for acceptance. New tasks use Supervisor v2, Writer v3 with typed email proposals, and Reviewer v2. Eligible paused tasks retain their original prompt versions and argument contracts. Leave historical acceptance runs and their approvals in place.

```powershell
$env:TOOLS_MODE = 'fixture'
$env:EVAL_MODE = 'live'
$env:LLM_PROVIDER = 'gemini'
$env:CACHE_DIR = Join-Path $PWD ('.cache/t06-manual-' + [guid]::NewGuid().ToString('N'))
Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue
make run-backend
```

In a second terminal at the same root, define these helpers. JSON bodies are UTF-8 files so Windows PowerShell passes their contents intact to curl.exe.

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
    $deps = @($step.depends_on)
    $inputs = @($step.inputs | ForEach-Object { $_.Trim() })
    if ($step.specialist -cne 'writer' -or $deps.Count -ne 1 -or
        $inputs -cnotcontains 'tool:send_email' -or $inputs -cnotcontains $deps[0] -or
        @($inputs | Where-Object { $_ -cnotin @($deps[0], 'tool:send_email', 'tool:read_file') }).Count -gt 0) {
        throw 'Approval is outside the expected split delivery assignment'
    }
    $address = '(?<recipient>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)'
    $assignment = [regex]::Match($step.description, '\Aemail (?:the )?(?:(?!and\b|then\b|or\b)[\w-]+ )+to ' + $address + '\.?\z', 'IgnoreCase')
    $confirmationPattern = '\A(?:email delivery confirmation|confirmation of (?:simulated )?email delivery|' +
        'confirmation that the email(?: (?:containing|with) (?:(?!and\b|then\b|or\b)[\w-]+ )*[\w-]+)?' +
        ' (?:has been|was) (?:sent|prepared|delivered)(?: to ' + $address + ')?|' +
        'confirmation that the (?:(?!and\b|then\b|or\b)[\w-]+ )+email has been submitted for sending)\.?\z'
    $confirmation = [regex]::Match($step.expected_output, $confirmationPattern, 'IgnoreCase')
    $recipient = $assignment.Groups['recipient'].Value
    $confirmedRecipient = $confirmation.Groups['recipient'].Value
    $proposal = $detail.proposed_action.arguments
    if (-not $assignment.Success -or -not $confirmation.Success -or
        ($confirmedRecipient -and $confirmedRecipient -cne $recipient) -or $proposal.to -cne $recipient -or
        -not $proposal.subject -or -not $proposal.body) {
        throw 'Delivery assignment or proposed arguments are ambiguous or inconsistent'
    }
    $upstream = @($task.plan.subtasks | Where-Object { $_.id -ceq $deps[0] })
    $reportState = @($task.subtasks | Where-Object { $_.id -ceq $deps[0] -and $_.status -ceq 'done' })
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

The following creates an isolated local verification database and scratch workspace, leaving them available for inspection. Choose an unused positive integer suffix. All model responses are scripted and tools run in fixture mode. The crash phase deliberately terminates only its own verification process with exit code 73 after the simulated artifact and its successful trace have been committed.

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

For the separate report and delivery scenario, use a distinct unused suffix for each crash boundary and append `--separate-delivery` to every invocation. The scenario denies the report Writer's out-of-scope call before approval, modifies the designated delivery's recipient before resume, and verifies the original report digest, exact multiline email arguments, and unchanged usage accounting after restart.
