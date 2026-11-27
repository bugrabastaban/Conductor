# Run from the repository root with Windows PowerShell 5.1.
$ErrorActionPreference = 'Stop'
$guide = Get-Content -Raw -Encoding UTF8 docs/t06-verification.md
$blocks = [regex]::Matches($guide, '(?ms)^\x60{3}powershell\r?\n(.*?)^\x60{3}\r?$')
foreach ($block in $blocks) { $null = [ScriptBlock]::Create($block.Groups[1].Value) }
. ([ScriptBlock]::Create($blocks[1].Groups[1].Value))

$fixtures = Get-Content -Raw -Encoding UTF8 tests/fixtures/t06_live_failures.json | ConvertFrom-Json
function Wait-Task($key) { $taskFixture }
function Get-PendingApprovals($key) { $pendingFixture }
function Get-Json($route) {
    if ($route -eq '/approvals/synthetic') { return $approvalFixture }
    if ($route -eq '/approvals?task_id=synthetic-task') { return $rowsFixture }
    throw "Unexpected mocked GET $route"
}
function Post-Json($route, $body) { $script:postCalls++; throw 'Unexpected approval submission' }
function Test-Path($LiteralPath, $PathType) {
    if ($LiteralPath -eq 'workspace/synthetic-task/report.md') { return $reportPresent }
    return $artifactPresent
}
function Get-Content([switch]$Raw, $LiteralPath) { $reportContent }

$script:postCalls = 0
$cases = @('exact', 'submitted', 'recipient-qualified', 'successfully', 'successfully-with-recipient',
    'wrong-confirmation-recipient', 'report-only', 'missing-tool', 'ambiguous', 'combined',
    'wrong-recipient', 'mismatched-task', 'upstream-pending', 'prior-delivery', 'missing-report', 'empty-report',
    'premature-artifact', 'extra-pending')
foreach ($case in $cases) {
    $plan = $fixtures.false_receipt_review.plan | ConvertTo-Json -Depth 20 | ConvertFrom-Json
    $report = $plan.subtasks[2]
    $delivery = $plan.subtasks[3]
    $delivery.description = 'Email the final recommendation report to team@example.com.'
    $delivery.expected_output = 'Confirmation that the recommendation email has been sent to team@example.com.'
    $reportPresent = $true
    $artifactPresent = $false
    $reportContent = 'Already published synthetic report'
    $stepState = [pscustomobject]@{id=$report.id;status='done'}
    $taskFixture = [pscustomobject]@{status='awaiting_approval';plan=$plan;subtasks=@($stepState)}
    $approvalFixture = [pscustomobject]@{
        id='synthetic';task_id='synthetic-task';subtask_id=$delivery.id;status='pending';
        level='approve_action';trigger='sensitive_tool';
        proposed_action=[pscustomobject]@{
            tool='send_email';arguments=[pscustomobject]@{to='team@example.com';subject='Report';body='Synthetic content'}
        }
    }
    $pendingFixture = @($approvalFixture)
    $rowsFixture = @($approvalFixture)
    switch ($case) {
        'submitted' { $delivery.expected_output = 'Confirmation that the recommendation email has been submitted for sending.' }
        'recipient-qualified' { $delivery.expected_output = 'Confirmation that the email containing the report has been sent to team@example.com.' }
        'successfully' { $delivery.expected_output = 'Confirmation that the recommendation email has been sent successfully.' }
        'successfully-with-recipient' { $delivery.expected_output = 'Confirmation that the recommendation email has been sent successfully to team@example.com.' }
        'wrong-confirmation-recipient' { $delivery.expected_output = 'Confirmation that the recommendation email has been sent successfully to wrong@example.test.' }
        'report-only' { $approvalFixture.subtask_id = $report.id }
        'missing-tool' { $delivery.inputs = @($report.id, 'tool:read_file') }
        'ambiguous' { $delivery.description += ' Write another report.' }
        'combined' { $delivery.inputs += 'tool:write_file' }
        'wrong-recipient' { $approvalFixture.proposed_action.arguments.to = 'wrong@example.test' }
        'mismatched-task' { $approvalFixture.task_id = 'other' }
        'upstream-pending' { $stepState.status = 'pending' }
        'prior-delivery' { $rowsFixture += [pscustomobject]@{id='older';trigger='sensitive_tool';status='resolved'} }
        'missing-report' { $reportPresent = $false }
        'empty-report' { $reportContent = '' }
        'premature-artifact' { $artifactPresent = $true }
        'extra-pending' { $pendingFixture += [pscustomobject]@{id='unexpected'} }
    }
    $failure = $null
    try { $result = @(Find-EmailApproval 'synthetic-task' 6>$null) } catch { $failure = $_ }
    if ($case -in 'exact','submitted','recipient-qualified','successfully','successfully-with-recipient') {
        if ($failure) { throw $failure }
        if ($result.Count -ne 1 -or $result[0].id -ne $approvalFixture.id) { throw "Invalid return for $case" }
    } elseif (-not $failure -or $failure.Exception.Message -notmatch '^(Approval|Proposed|Unexpected|Found|Expected)') {
        throw "No controlled denial for $case. $failure"
    }
}
if ($script:postCalls -ne 0) { throw 'The inspection helper attempted an approval submission' }
"Verified $($blocks.Count) guide blocks and $($cases.Count) helper cases on PowerShell $($PSVersionTable.PSVersion)."
