# T12-B staged provider comparison

**Partial — known provider limitation; full measurement acceptance criteria not satisfied.** The owner closed this collection effort with partial evidence. The commands below record the campaign protocol. [Measured results and original reports](../reports/provider-comparison-partial/README.md)

The campaign compares all 12 frozen dev tasks at run indices 0, 1 and 2. Each setup has 36 task observations, three dev rail-pair comparisons where eligible, a separate 20-case Judge calibration set and a separate 20-case standalone Reviewer set.

| Setup | Agent and inline Reviewer | Independent Judge |
|---|---|---|
| A | Gemini `gemini-3.5-flash-lite` | Groq `openai/gpt-oss-120b` |
| B | Groq `openai/gpt-oss-120b` | Gemini `gemini-3.5-flash-lite` |

Both Judges use Judge v1 at temperature 0. They calibrate on the same frozen 20 human-labeled cases. Judge identity still varies with setup, so Judge-dependent differences combine generation and grading effects. The runner uses the pinned graph defaults, local MiniLM, relevance 0.3, fixture tools and the accepted `memory_comparison_v2`. Each task and each rail arm starts with separate state and cache storage. The run index stays fixed across processes for that repeat.

## Pin an isolated campaign

Use Windows PowerShell 5.1 or later. Run each command on its own line. The main checkout supplies the installed Python environment and the original dotenv path. The campaign checkout holds its own journal, fixture workspaces, responses and reports.

```powershell
$repo = (Resolve-Path 'C:/Users/Asus/Desktop/agent_orc').Path
$pin = Read-Host 'Full owner-approved T12-B execution commit'
if ($pin -notmatch '^[0-9a-f]{40}$') { throw 'Use the full lowercase execution commit' }
$checkout = Join-Path (Split-Path $repo -Parent) ('conductor-provider-comparison-' + $pin)
if (Test-Path -LiteralPath $checkout) { throw 'Inspect the existing checkout before proceeding' }
$py = (Resolve-Path (Join-Path $repo '.venv/Scripts/python.exe')).Path.Replace('\','/')
git clone --local --no-hardlinks --no-checkout -- "$repo" "$checkout"
if ($LASTEXITCODE) { throw 'Clone failed' }
git -C "$checkout" checkout --detach "$pin"
if ($LASTEXITCODE) { throw 'Checkout failed' }
Set-Location -LiteralPath "$checkout"
if ((git rev-parse HEAD) -ne $pin -or (git status --porcelain) -or (Test-Path -LiteralPath '.env')) { throw 'Unexpected checkout state' }
$campaign = Join-Path $checkout '.cache/provider-comparison'
$env:EVAL_MODE = 'replay'
$env:TOOLS_MODE = 'fixture'
$env:GEMINI_MODEL = 'gemini-3.5-flash-lite'
$env:GROQ_MODEL = 'openai/gpt-oss-120b'
$env:MEMORY_MIN_RELEVANCE = '0.3'
$env:GEMINI_RPM = '15'
$env:GROQ_RPM = '3'
uv run --offline --no-project --no-env-file "$py" -B -m eval.run_provider_comparison check --revision "$pin"
uv run --offline --no-project --no-env-file "$py" -B -c "from conductor.config.settings import Settings; cfg = Settings(_env_file=None); assert (cfg.gemini_rpm, cfg.groq_rpm, cfg.eval_mode, cfg.tools_mode) == (15, 3, 'replay', 'fixture'); print('Gemini/Groq RPM 15/3, replay mode, fixture tools')"
```

Check the returned revision, dataset and prompt digests, both agent and Judge identities, comparison digest and effective graph settings. The program fixes the agent provider according to the selected setup. The first live command creates `journal.sqlite` under the new campaign directory. The dry-runs and configuration check leave it absent. Confirm local MiniLM weights are installed before collection. The runner checks for the local weights before loading an embedding model.

### Dry-run every window

Run these credential-free commands in the pinned checkout. They print all frozen case memberships, explicit indices and request allowances. The loops here perform dry-runs.

```powershell
foreach ($setup in @('A','B')) { foreach ($kind in @('calibration','reviewer')) { uv run --offline --no-project --no-env-file "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup $setup --kind $kind --run-index 0 --segment all --dry-run; if ($LASTEXITCODE) { throw 'Auxiliary dry-run failed' } } }
foreach ($index in 0..2) { uv run --offline --no-project --no-env-file "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup A --kind tasks --run-index $index --segment all --dry-run; if ($LASTEXITCODE) { throw 'Setup A dry-run failed' } }
foreach ($index in 0..2) { foreach ($segment in @('first','second')) { uv run --offline --no-project --no-env-file "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup B --kind tasks --run-index $index --segment $segment --dry-run; if ($LASTEXITCODE) { throw 'Setup B dry-run failed' } } }
if (Test-Path -LiteralPath $campaign) { throw 'Inspect unexpected campaign files before live collection' }
```

## Budget and stop conditions

The following values are workload estimates from T11 dev and T12-A, with agent and Judge token mixes carried across providers for Setup B. Each Judge calibration and standalone Reviewer window allows two attempts per planned case in the request estimate. Task estimates use 25 agent calls per task, deliverable criteria plus 15%, and up to four attempts for the single v2 judgment when applicable. Actual admission debits every dispatch against the supplied request allowance.

| Window | Gemini request allowance | Groq request allowance | Gemini input / output proxy | Groq input / output proxy |
|---|---:|---:|---:|---:|
| A Judge calibration | 0 | 40 | 0 / 0 | 6,541 / 4,655 |
| B Judge calibration | 40 | 0 | 6,541 / 4,655 | 0 / 0 |
| A standalone Reviewer | 40 | 0 | 12,969 / 3,664 | 0 / 0 |
| B standalone Reviewer | 0 | 40 | 0 / 0 | 12,969 / 3,664 |
| A complete repeat | 300 | 18 | 127,520 / 20,818 | 10,360 / 2,128 |
| B first six tasks | 7 | 150 | 4,076 / 834 | 61,277 / 10,847 |
| B second six tasks and eligible v2 judgment | 11 | 150 | 6,284 / 1,294 | 66,243 / 9,971 |

Across all windows the proxy is 1,020,614 tokens and USD 0.4341042 notional cost. The cumulative request planning allowances are 1,034 per provider. Historical T11 recorded three recovered Gemini 429s. Usage from failed or unobserved responses can be incomplete. Live Groq agent workload, Gemini Judge workload and current provider-side quotas are unmeasured. [T11 dev evidence](t11-verification.md#window-2-live-dev-baseline) [T12-A v2 evidence](t12-memory-verification.md#accepted-v2-sensitivity-observation-and-dev-phase-closure)

Confirm actual account headroom, reset times and any other traffic before **each** window. Historical ceilings are Gemini 15 RPM, 500 RPD and 250,000 TPM with no confirmed TPD, and Groq 30 RPM, 1,000 RPD, 8,000 TPM and 200,000 TPD. Schedule one clean reset window for each A repeat and each B half, interleaving by repeat where practical. Schedule the four auxiliary windows serially, on a separate clean quota day if the dashboards allow. Leave at least a minute between processes sharing a provider. Plan approximately 25–30 minutes for an A repeat and up to 75–90 minutes for a B half. Token admission may pace more slowly. Confirm enough headroom for the selected request allowance and estimated token work plus retries. [Historical quota evidence](budget.md#account-limits-and-enforcement)

The evaluation policy counts attempts before adapter dispatch and observes reported counts when available. It estimates input from the full UTF-8 request identity at three bytes per token, including messages, schema and tools, and reserves 1,024 additional tokens for output. It holds that reservation while a call is in flight. On settlement it uses the observed total, or retains a conservative charge when usage is missing. The per-window ledger includes failed attempts and recovery retries. Groq admission uses at most 6,000 locally estimated rolling tokens per minute and the explicitly confirmed window token allowance. Request pacing and reservation checks share an admission point. This is a **supervised estimate**. Server tokenization, reasoning overhead and other account traffic can exceed the estimate, and the adapters leave completion capacity unchanged.

Stop on an underestimated reservation, missing usage on a returned response, depleted allowance, persistent throttling, a nonretryable provider error, safety or privacy hit, or Groq task deadline or pacing conflict. Inspect the observed schema and quota evidence on any malformed response and pause for sustained provider errors. The existing 600-second task deadline and retry wait budget apply during pacing. If they conflict with Groq admission, preserve the stopped cell and seek an owner decision. Model schema rejection, task failure, provider failure, cache assistance and an unevaluated case have distinct evidence.

## Owner-authorized live windows

Start a live invocation only with separate owner authorization and confirmed headroom. Pass the planned request count only after confirmation, and enter a freshly confirmed Groq token allocation for every Groq window. Add `--gemini-tokens <confirmed-window-tokens>` when a Gemini token allocation is known. Keep the local 3 RPM Groq pace from the setup above.

```powershell
$dotenv = (Resolve-Path (Join-Path $repo '.env')).Path.Replace('\','/')
$env:EVAL_MODE = 'live'
$groqTokens = [int](Read-Host 'Confirmed local Groq token allowance for this window')
```

### Both Judge calibrations and both standalone Reviewer sets

Run each line in its confirmed window. Refresh `$groqTokens` before each Groq invocation. Calibration evaluates the independent Judge for the named setup. Standalone Reviewer evaluates that setup's agent model using the frozen balanced Reviewer labels.

```powershell
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup A --kind calibration --run-index 0 --segment all --live --groq-requests 40 --groq-tokens $groqTokens
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup B --kind calibration --run-index 0 --segment all --live --gemini-requests 40
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup A --kind reviewer --run-index 0 --segment all --live --gemini-requests 40
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup B --kind reviewer --run-index 0 --segment all --live --groq-requests 40 --groq-tokens $groqTokens
```

### Setup A complete repeats

Select one explicit repeat index for the confirmed window. Repeat the procedure for indices 0, 1 and 2 at separate resets.

```powershell
$index = [int](Read-Host 'Authorized repeat index 0, 1 or 2')
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup A --kind tasks --run-index $index --segment all --live --gemini-requests 300 --groq-requests 18 --groq-tokens $groqTokens
```

### Setup B six-task segments

The first Groq agent window is the **first six actual tasks of index 0**. Preserve the outcome and review its schema acceptance, observed input/output tokens, pacing, timeouts and provider errors with the owner before any further Groq agent window. Inspect `dispatch_accounting` and `window_quota` in its source report. Confirm that all six cells sealed and the campaign remains viable under the fixed deadline. The runner checks first-segment coverage and requires explicit acknowledgement in later B task commands.

```powershell
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup B --kind tasks --run-index 0 --segment first --live --gemini-requests 7 --groq-requests 150 --groq-tokens $groqTokens
```

After the owner reviews that observation, use the second command below for repeat 0. Use both segments in separate clean windows for repeat 1 and then repeat 2. The second segment keeps both rail arms together and gives each arm its own cache.

```powershell
$index = [int](Read-Host 'Authorized Groq repeat index 0, 1 or 2')
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup B --kind tasks --run-index $index --segment first --live --gemini-requests 7 --groq-requests 150 --groq-tokens $groqTokens --reviewed-first-groq-segment
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_provider_comparison collect --campaign "$campaign" --setup B --kind tasks --run-index $index --segment second --live --gemini-requests 11 --groq-requests 150 --groq-tokens $groqTokens --reviewed-first-groq-segment
```

The first-segment command with the review flag is for indices 1 and 2. A previously completed index 0 first segment is refused. Keep three repeats unless measured constraints justify an owner-approved change.

## Inspect, resume and aggregate offline

On an operator stop, use Ctrl+C once and allow the process to seal the window. Inspect the printed report and journal before proceeding. Each cell is claimed before the first call. A claim without a finalized result, a partial result or an unsealed window requires owner review. The journal preserves all recorded dispatches and the workspace and cache stay in the cell directory. An unsealed window can be inspected in status. Aggregation uses sealed source receipts and identifies unsealed windows separately.

```powershell
$env:EVAL_MODE = 'replay'
uv run --offline --no-project --no-env-file "$py" -B -m eval.run_provider_comparison status --campaign "$campaign"
uv run --offline --no-project --no-env-file "$py" -B -m eval.run_provider_comparison aggregate --campaign "$campaign" --partial
```

An authorized resume at a sealed cell boundary uses the original window command plus `--resume` and refreshed allowances. It visits only genuinely unstarted cells in that selection. Completed cells, including negative observations, keep their original indices and evidence. A selection containing an interrupted cell is refused. Preserve the original claims and ask the owner to decide how to handle that evidence. This runner has no reset or retry override.

The complete aggregate requires all 36 unique task/index cells per setup and both companion case sets and rail-pair records. Unavailable v2 judgments are explicit outcomes with no uplift verdict. Aggregation recomputes Wilson intervals, coverage, repeat consistency and distributions from the observations. It validates both report-file hashes per source window against the journal and checks the execution identity, ordered membership and per-observation keys. Report periodic progress as partial even when some metrics are defined. The five frozen families and repeated tasks make marginal intervals descriptive. Use deterministic paired outcomes separately from Judge-dependent results. Describe sub-five-point differences without an improvement claim.

```powershell
uv run --offline --no-project --no-env-file "$py" -B -m eval.run_provider_comparison aggregate --campaign "$campaign"
```

## Preserve reports and caches

With the campaign stopped, retain `journal.sqlite`, `cells/` and `reports/` together. Copy the campaign to a fresh external evidence directory, then compare relative paths and SHA-256 values. Keep provider caches and workspaces in private evidence storage. Reports under `reports/window-*/` are source artifacts. Each aggregation gets a fresh `reports/aggregate-*/` directory.

```powershell
$backup = Read-Host 'Fresh absolute path for the campaign evidence backup'
if ((Test-Path -LiteralPath $backup) -or ([IO.Path]::GetFullPath($backup).StartsWith(([IO.Path]::GetFullPath($campaign) + '\'), [StringComparison]::OrdinalIgnoreCase))) { throw 'Choose a fresh path outside the campaign' }
Copy-Item -LiteralPath "$campaign" -Destination "$backup" -Recurse
$source = (Resolve-Path -LiteralPath $campaign).Path
$copy = (Resolve-Path -LiteralPath $backup).Path
$sourceHashes = @(Get-ChildItem -LiteralPath $source -Recurse -File | ForEach-Object { $_.FullName.Substring($source.Length) + ' ' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash })
$backupHashes = @(Get-ChildItem -LiteralPath $copy -Recurse -File | ForEach-Object { $_.FullName.Substring($copy.Length) + ' ' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash })
if (Compare-Object $sourceHashes $backupHashes) { throw 'Backup hashes differ' }
```

The owner can review the aggregate and source report pairs for subsequent evidence preservation. Verify report bytes again after staging in Git so line-ending conversion cannot alter the source hashes.

## Offline verification

- Implementation revision `9d0d3ebf301b9a4dda0e654c46872f166ed45c23` passed the clean detached checkout identity check. The frozen package SHA-256 was `847d890bded9de0c846b326fe0b5978cd7ed418abefc0c15f430796ad51bd922`. The `memory_comparison_v2` format SHA-256 was `86998c3d298f2356f447d807c90f4b362c6df31034e55fbc9ece7ee1df51077d`.
- All 13 window dry-runs passed as separate processes with explicit repeat indices and no campaign state created. Windows PowerShell 5.1 parsed all 51 single-line commands, and the credential-free settings assertion verified Gemini 15 RPM and Groq 3 RPM. The regression suite exercised reciprocal model transport with mock HTTP, isolated memory arms with FakeLLM, concurrent and retry admission, durable claims across journal reopenings, and full and partial aggregation with invalid provenance rejection.
- With credentials cleared and no dotenv in the test checkout, the focused suite passed 84 tests. The new comparison test file passed all 22 cases on its own. `make lint` passed Ruff, mypy, ESLint and TypeScript. `make test` passed 466 backend and 50 frontend tests.
- All 12 original T11 report files matched their recorded hashes. The fingerprints for the 284 baseline cache entries and 132 preliminary cache entries matched. The four T12-A original and sensitivity reports, the 47-file original campaign fingerprint covering 31 cache entries and both arms, and the single sensitivity cache entry also matched.
- At this preflight, live collection still awaited owner approval. The first authorized Groq agent segment later exposed the limitation documented below.

## Owner-approved partial closure

On December 3, 2026, the owner accepted retention of the partial evidence. The completed record covers 93 of 158 observations, including all 80 auxiliary cases, 12 Setup A task observations with nine successes, and one Setup A memory comparison. Setup B has no complete task observation. One cell is interrupted and 64 are unstarted. The required two-setup, three-repeat dev measurements, paired outcomes, and repeat consistency remain unmet. The standalone Reviewer and Judge calibration results in the archived report remain valid observations on their frozen cases.

The campaign at `9d0d3ebf301b9a4dda0e654c46872f166ed45c23` stopped on HTTP 400 during Researcher dispatch 6 in `B/tasks/0/research_summary-001`, after an inline Reviewer rejection. The sanitized diagnostic patch `ad1d3a25fc9c07f8a48c20f4e63822866d32070f` and runner `94661abf8a26d024e7c988cd5aafb57595e4daa8` enabled one isolated owner probe. It reproduced HTTP 400 with `structured_output_rejected` and remains outside the evaluation denominators. The historical response category is unconfirmed. The investigation established no specific schema incompatibility or client request-construction defect. The owner chose to preserve the interruption and conserve quota. [Execution sequence and separate probe](../reports/provider-comparison-partial/README.md#interrupted-groq-cell-and-separate-probe)

Evidence commit `af422e611e0fea1c45caafe38a8c756021e5e1d5` preserves the authoritative aggregate pair, six source window pairs, and sanitized probe report. All 15 artifact hashes matched in the staging index and committed blobs. The read-only verifier reconciled six source receipts, window membership, recorded dispatches and aggregate metrics. Successful graph trace request keys matched their cache entries, and the auxiliary and independent Judge keys matched reconstructed requests. The campaign fingerprint for 324 files remains `3843eeabc19349a880530afc75a70226a76ed46b38c808c744005c680d5acb23`. The 322-file backup fingerprint remains `ce5406348cc329c6816008c55d264187a721d871f845dbdb4159d5b4df8c9f27`. The two files added after backup are the latest aggregate pair. The interrupted task state, cache, journal, and approvals remain in the original evidence stores.

Closure verification passed `make lint` and `make test` in an isolated checkout with provider credentials cleared. The suite passed 498 backend and 50 frontend tests. This closure used no live provider requests.

A future collection would require separate authorization, a fresh pinned checkout and campaign identity, isolated caches, the frozen dev set, and an explicit quota plan. Collect both setups and all three repeat indices under that campaign's comparable conditions before computing paired or consistency metrics. The original interrupted cell stays in the partial archive. The old and new observations retain separate provenance and denominators.

The T12-C handoff identifies eligible sealed task observations and separates revision, goal-family, and repeated measurements. Classifying failures and selecting a prompt improvement remain pending owner instruction. [T12-C handoff](../reports/provider-comparison-partial/README.md#t12-c-handoff)
