# T12-A memory evaluation and live preflight

**Status.** Offline infrastructure for T12 item 1. Live collection and any change to the production relevance threshold require owner review. The T11 owner closure is `4391529`. The starting worktree contained only the unstaged `.env.example`, SHA-256 `50af68069b624ab7339b088bf7c81d09c032a7ae11f3b1ebc2fe4bcbe726978a`. All eight committed T11 report files matched the recorded SHA-256 values. [T11 provenance and acceptance](t11-verification.md#final-t11-baseline-and-acceptance-verification)

## What the experiment measures

The loader checks that each pair shares the goal, seed, checks, fixture and family. The manifest assigns memory off/on to dev `memory_pair-001/002` (rail) and held-out `memory_pair-003/004` (storage). Each arm gets its own SQLite database, checkpoint saver, Chroma store and workspace. Seeding both stores gives them identical initial contents. Within a pair the deterministic user and task IDs, clock, model settings and run index 0 match. The off flag disables retrieval and post-completion extraction. The on flag permits both.

Chroma filters by user, ranks with cosine distance and retains items with `1 - distance > memory_min_relevance`. The production service returns memory objects and drops the distance. The evaluation reports exact expected and retrieved IDs and records null for unavailable retrieval scores. The independent local threshold diagnostic below computes cosine directly.

A memory hit requires every expected ID in the successful retrieval event. An observed empty result is a miss. A missing or failed observation is unmeasured. The runner inspects actual Supervisor user messages at the indexed call boundary, including a corrective planning attempt if one occurred. It parses the delimited JSON block and records which seed texts and kinds matched. Retrieval and prompt injection have independent evidence.

**Verified T11 measurement issue.** The two arms deliberately share a logical family and run index. The shared T11 cache could therefore return off-condition responses when the on-condition request was identical. T12 uses separate cache directories for every arm and for comparison. All calls in a window share one rate limiter. Live collection reserves a fresh split directory exclusively and refuses to overwrite an existing one. Replay looks in the original arm directory using the original key algorithm. A cached or replayed task condition cannot earn a new live uplift judgment.

The independent Groq Judge compares the complete masked plans, the prior lessons and planning-request evidence. A pass requires the on plan to reflect a relevant prior lesson **and** be at least as good as the off plan on the same goal. It uses the existing binary schema, Judge v1 at temperature zero and a versioned comparison criterion. Each pair retains both task rows, deterministic failures, task status, usage and cost by agent, active task duration, deliverable judgments and comparison verdict, reason, usage and elapsed time. [Plan comparison criterion](../eval/memory_uplift_v1.md)

Both rates include counts and 95% Wilson intervals. An invalid or unavailable judgment contributes an unmeasured comparison and its error. The denominator counts valid comparisons and zero eligible judgments yields an undefined rate. Report the missing count alongside any rate. Two families make the combined result **indicative only**. A difference between plans may also reflect model variability. One repeat cannot measure three-repeat consistency.

## Dev-only threshold procedure

Run from a checkout with the installed local MiniLM weights. The diagnostic reads only `datasets/tasks/dev.jsonl`, collapses duplicate goals and scores the rail seed against each distinct dev goal.

```powershell
uv run --offline --no-project --no-env-file "$py" -m eval.memory_threshold
```

At 0.3, two of 11 distinct dev goals passed the strict cutoff. The matched goal scored **0.549104** and the related ten-ride fare problem scored **0.528049**. Nine other goals scored at most **0.298548**. The related problem is a plausible relevant result. The other dev goals are potential controls and lack human relevance labels.

For a proposed sweep, label each unique dev goal/seed match relevant, irrelevant or uncertain before selecting a candidate. Evaluate 0.3 and the midpoints between adjacent distinct dev scores. Apply the same strict inequality as production. Tabulate retained positives, admitted negatives and uncertain examples separately. Lower cutoffs can admit irrelevant context. Higher cutoffs can suppress useful related experience. With one designed positive and no adjudicated negatives, the evidence does not justify changing 0.3. Keep it fixed for preflight. Held-out scores and outcomes have no role in this procedure.

## Proposed windows and budget

The proposed run has one observation per condition per pair. SPEC §13.2 discusses three repeats and §13.7 permits a quota-driven reduction. The owner must approve the one-repeat sampling plan before collection. The proposal leaves three-repeat consistency undefined and reserves held-out execution for the single final test-split run under T12 item 4.

| Authorized window needed | Agent estimate | Judge estimate | Time at configured request ceilings |
|---|---:|---:|---|
| Dev rail pair | 50 Gemini | 6 Groq | 3.3 and 1.2 minutes |
| Eventual final 12-task test split, including storage pair | 300 Gemini | 17 Groq | 20.0 and 3.4 minutes |
| Offline combination | 0 | 0 | Local file processing |

These cold-cache estimates include retry allowance and are not hard caps. The prior dev pair consumed 36,032 reported Gemini tokens and 4,506 Groq deliverable-judge tokens, with 115.609 seconds of combined active task time. The extra comparative Judge prompt has no measured token distribution. For scale the full T11 dev window took 557.656 seconds and used 159,484 observed tokens. Allow several minutes for the dev pair and tens of minutes for the final split, subject to retries, task lengths and token limits.

Confirm remaining dashboard headroom for both providers immediately before each window. The proposed process limits are Gemini 15 RPM and Groq 5 RPM. The documented account ceilings are Gemini 500 RPD and 250,000 TPM, and Groq 1,000 RPD, 8,000 TPM and 200,000 TPD. The runner refuses an estimate exceeding its configured daily request budget. Prior account usage and rolling token limits require separate monitoring. [Provider budget](budget.md)

## PowerShell 5.1 protocol for a later approved window

Use a fresh checkout of the exact owner-approved execution commit with the reviewed threshold and production prompts. Use the **same revision** for both split reports. If later T12 work changes prompts, threshold or revision before the final held-out window, obtain owner approval for a compatible dev pair measurement at the final revision. The combiner rejects incompatible reports.

```powershell
$repo = (Resolve-Path 'C:/Users/Asus/Desktop/agent_orc').Path
$pin = Read-Host 'Owner-approved full execution commit'
$campaign = Join-Path (Split-Path $repo -Parent) ("conductor-memory-" + $pin)
$py = (Resolve-Path (Join-Path $repo '.venv/Scripts/python.exe')).Path.Replace('\','/')
$dotenv = (Resolve-Path (Join-Path $repo '.env')).Path.Replace('\','/')
if (Test-Path -LiteralPath $campaign) { throw 'Inspect the existing campaign before proceeding' }
git clone --local --no-hardlinks --no-checkout -- "$repo" "$campaign"; if ($LASTEXITCODE) { throw 'Clone failed' }
git -C "$campaign" checkout --detach "$pin"; if ($LASTEXITCODE) { throw 'Checkout failed' }
Set-Location -LiteralPath "$campaign"
if ((git rev-parse HEAD) -ne $pin -or (git status --porcelain) -or (Test-Path -LiteralPath '.env')) { throw 'Unexpected execution checkout' }
$env:EVAL_MODE='live'; $env:TOOLS_MODE='fixture'; $env:LLM_PROVIDER='gemini'; $env:GEMINI_MODEL='gemini-3.5-flash-lite'; $env:GROQ_MODEL='openai/gpt-oss-120b'; $env:GEMINI_RPM='15'; $env:GROQ_RPM='5'; $env:MEMORY_MIN_RELEVANCE='0.3'
Remove-Item Env:CONDUCTOR_EVAL_ARGS -ErrorAction SilentlyContinue
uv run --offline --no-project --env-file "$dotenv" "$py" -c "from eval.common import judge_config; from conductor.config.settings import Settings; s=Settings(); assert s.gemini_api_key and s.groq_api_key and (s.eval_mode,s.tools_mode,s.llm_model,judge_config(s).llm_model,s.gemini_rpm,s.groq_rpm,s.memory_min_relevance)==('live','fixture','gemini-3.5-flash-lite','openai/gpt-oss-120b',15,5,0.3); print('Configuration verified')"; if ($LASTEXITCODE) { throw 'Configuration failed' }
uv run --offline --no-project --env-file "$dotenv" "$py" -m eval.run_memory --dry-run
```

After explicit dev-window approval and quota confirmation, the following command runs the rail pair once. The two task arms and comparison have separate directories under `.cache/memory-evaluation/dev/`. Preserve the printed `reports/<UTC>_memory.json` path and its Markdown companion.

```powershell
uv run --offline --no-project --env-file "$dotenv" "$py" -m eval.run_memory
```

At the separately approved final held-out window, restore the same process settings, validate the checkout, dry-run and verify quotas again. This single full-split invocation uses the production scenario runner, collects both storage arms in the normal dataset order, and writes a complete `reports/<UTC>_tasks.json` plus its Markdown. It also writes the held-out memory report with the source task report's filename and digest.

```powershell
uv run --offline --no-project --env-file "$dotenv" "$py" -m eval.run_memory --final-test --dry-run
uv run --offline --no-project --env-file "$dotenv" "$py" -m eval.run_memory --final-test
```

Monitor provider errors and quota dashboards during each live command. Interrupt on persistent throttling, unexpected provider or structured-output failures, or uncertain quota. Keep all partial state, cache entries and reports and inspect before further execution. Exit 2 can record valid failed task checks or an unavailable comparison. Preserve negative verdicts. Do not rerun the held-out split to obtain a missing verdict.

Combine the two original memory JSONs offline with the final tasks JSON alongside the held-out source. The merger checks frozen identity, models, settings, revision, split membership and exact equality of both held-out observations with the full-split source. It writes `reports/<UTC>_staged_memory.{json,md}` with both pair outcomes and source hashes.

```powershell
$devMemory = Read-Host 'Complete dev memory JSON path'
$testMemory = Read-Host 'Complete final held-out memory JSON path'
$env:EVAL_MODE='replay'
uv run --offline --no-project --no-env-file "$py" -m eval.run_memory --combine "$devMemory" "$testMemory"
```

## Offline verification

The implementation commit is `040a252`. In an isolated checkout with identical implementation and test files, provider credentials cleared, fixture tools and replay mode, `make lint` passed Ruff checks and formatting on 150 files, strict mypy on 72 source files, ESLint and TypeScript. `make test` passed 441 backend tests in 113.41 seconds and 50 frontend tests in 20.07 seconds. The focused command `python -m pytest tests/test_t12_memory_eval.py tests/test_t11_eval.py::test_seed_retrieval_and_run_storage_isolation -q -p no:cacheprovider` passed 12 tests in 6.57 seconds. The tests exercised both a hit and a miss for the frozen dev pair using FakeLLM and deterministic vectors. The final-split merger used constructed report inputs in temporary storage.

Both `make eval-memory ARGS=--dry-run` and `make eval-memory 'ARGS=--final-test --dry-run'` exited 0 with the campaign limits of 15 and 5 RPM. Read-only verification matched all 12 original report files across the two T11 checkouts, including the eight committed files. The ordered fingerprints matched for all 284 baseline and 132 preliminary cache entries. No live T12 memory result has been collected.
