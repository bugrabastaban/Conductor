# T12-A memory evaluation and live preflight

**Status.** The T12-A dev phase is closed. The owner accepted the single v2 comparison-only observation on the original dev plans. The relevance threshold `memory_min_relevance` is 0.3. The T11 owner closure is `4391529`. The starting worktree contained only the unstaged `.env.example`, SHA-256 `50af68069b624ab7339b088bf7c81d09c032a7ae11f3b1ebc2fe4bcbe726978a`. All eight committed T11 report files matched the recorded SHA-256 values. [T11 provenance and acceptance](t11-verification.md#final-t11-baseline-and-acceptance-verification)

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

Both `make eval-memory ARGS=--dry-run` and `make eval-memory 'ARGS=--final-test --dry-run'` exited 0 with the campaign limits of 15 and 5 RPM. Read-only verification matched all 12 original report files across the two T11 checkouts, including the eight committed files. The ordered fingerprints matched for all 284 baseline and 132 preliminary cache entries. These offline checks preceded the owner-run dev measurement.

## Owner-run dev pair and comparative Judge investigation

The owner ran the dev pair once at `f5f9c38b2c1a36cc33f78c1cb0662ef9df870979`, with fixture tools, MiniLM at 0.3 and run index 0. Both arms completed and produced valid plans. OFF failed the scenario after one of two deliverable checks passed. ON passed both. Both recommended the $37.60 mixed purchase. Only ON passed the comparison with two $56-total passes. OFF had zero retrievals and extractions. ON retrieved `pair-rail-seed-0`, supplied the lesson to its Supervisor, and extracted once.

| Original dev observation | Result | 95% Wilson interval |
|---|---:|---:|
| Seed hit | 1/1 | 20.65–100% |
| Memory plan uplift | **0/1** | 0–79.35% |

The original comparison remains in its denominator. Gemini recorded 26 billable responses and 31,878 tokens. Groq recorded five billable responses and 5,659 tokens. The combined 37,537 tokens cost USD 0.0203932 at the notional prices. These counts measure responses with usage. Actual HTTP attempt and retry counts are unavailable.

The original checkout is `C:/Users/Asus/Desktop/conductor-memory-f5f9c38b2c1a36cc33f78c1cb0662ef9df870979`. Commit `84ccfea` preserves both original report files byte-for-byte.

| Report | SHA-256 |
|---|---|
| [Original JSON](../reports/20261202T123050420459Z_memory.json) | `6704f3c260d43cf548d349e2520955eef1e80a7c0b330ba8bc2b4c905efd02e6` |
| [Original Markdown](../reports/20261202T123050420459Z_memory.md) | `7fa587467f199176d29f9e37573bf10f2eab65ab2391b3d424689ff20a53e896` |

The owner accepted investigation finding B. The Judge's recorded FAIL reason says the memory-on plan was absent. Offline reconstruction produced the original comparison-cache key `9daad1af895e24b4cb3bbc1d25e6afc8d7f7e21f229c4cc3847adb33b7eb45a3`. Parsing the reconstructed user message recovered both complete three-subtask plans, the frozen lesson and the actual ON planning-request evidence. The Groq adapter passed them through serialization in a mock transport. The cache contains the response, so this is a key-matched reconstruction. There is no historical wire capture. V1 supplied the ON plan as a JSON string in `deliverable` and the OFF plan as an object in `evidence.memory_off_plan`. The reason conflicts with the reconstructed input. The impact of that formatting on the model's reasoning is unknown.

## V2 comparison-only sensitivity protocol

Implementation `788fcd57668155cabb199d26cfa123d5b902f980` sends `memory_off_plan` and `memory_on_plan` as sibling JSON objects. It carries the same criterion, frozen lesson and ON planning-request evidence. Both the ordinary deliverable Judge and comparative Judge use the existing independent binary response schema and temperature 0. The historical request can be reproduced at the original execution revision.

| Identity | SHA-256 |
|---|---|
| Substantive criterion `memory_uplift_v1` | `283b57697f6573373b1260342dd2753007fc6ad28db205d011870a478777f564` |
| Format `memory_comparison_v2` | `86998c3d298f2356f447d807c90f4b362c6df31034e55fbc9ece7ee1df51077d` |
| V2 request for the two original dev plans | `3085fc81d165d62ccbc7f7e7893dfea280fe4dcc92359e93a5f5f37d15f0bb7b` |

The format digest hashes the UTF-8 user JSON layout with its actual criterion and format ID, empty plan objects, and empty lesson and request-evidence lists. The request key also identifies the populated messages, provider, model, temperature, response schema and run index. The sensitivity runner verifies both committed source file hashes and the dataset digest before building that request.

The following single-line Windows PowerShell commands prepare a **separate checkout** and run the offline preflight. Use the main repository's installed Python. Keep the original owner campaign separate.

```powershell
$repo = (Resolve-Path 'C:/Users/Asus/Desktop/agent_orc').Path
$pin = '788fcd57668155cabb199d26cfa123d5b902f980'
$dst = Join-Path (Split-Path $repo -Parent) ('conductor-sensitivity-' + $pin)
$py = (Resolve-Path (Join-Path $repo '.venv/Scripts/python.exe')).Path.Replace('\','/')
$dotenv = (Resolve-Path (Join-Path $repo '.env')).Path.Replace('\','/')
if (Test-Path -LiteralPath $dst) { throw 'Inspect the existing sensitivity checkout before proceeding' }
git clone --local --no-hardlinks --no-checkout -- "$repo" "$dst"; if ($LASTEXITCODE) { throw 'Clone failed' }
git -C "$dst" checkout --detach "$pin"; if ($LASTEXITCODE) { throw 'Checkout failed' }
Set-Location -LiteralPath "$dst"
if ((git rev-parse HEAD) -ne $pin -or (git status --porcelain) -or (Test-Path -LiteralPath '.env')) { throw 'Unexpected checkout state' }
$env:EVAL_MODE='replay'; $env:TOOLS_MODE='fixture'; $env:LLM_PROVIDER='gemini'; $env:GEMINI_MODEL='gemini-3.5-flash-lite'; $env:GROQ_MODEL='openai/gpt-oss-120b'; $env:GROQ_RPM='5'; $env:MEMORY_MIN_RELEVANCE='0.3'
uv run --offline --no-project --no-env-file "$py" -m eval.memory_sensitivity --dry-run
```

The preflight budget covered one successful Groq response with up to four total attempts under the existing retry policy. The original comparison consumed 1,012 input and 256 output tokens. The runner uses zero Gemini, embedding or Tavily requests. The authorized live invocation for the recorded sensitivity observation is shown below.

```powershell
$env:EVAL_MODE='live'; uv run --offline --no-project --env-file "$dotenv" "$py" -m eval.memory_sensitivity --live
```

The new cache directory `.cache/memory-sensitivity/<v2-request-key>/` must be fresh. The runner uses the persisted masked plans and invokes only the Judge. It writes `reports/sensitivity/<UTC>_memory_sensitivity.{json,md}` with source hashes and revision, format ID and digest, request key, verdict or error, reason where available, observed usage, notional cost and elapsed comparison time. Review a failure or an existing cache before taking further action. This report has its own kind and no uplift denominator.

**Final measurement compatibility.** The staged merger requires matching execution revisions, dataset, prompts, settings and comparison format metadata. The original v1 dev observation cannot be combined with a v2 held-out observation. The sensitivity report cannot replace a dev pair measurement. At one repeat, a compatible new full dev pair at the final pinned revision would require an estimated **50 Gemini and 6 Groq requests**, including the comparative judgment and retry allowance. That is a separate decision from the Groq-only sensitivity check. The eventual single full held-out split at the same revision retains its estimate of **300 Gemini and 17 Groq requests**.

### V2 offline verification

The credential-free dry-run exited 0 with the v2 format digest and request key above. All 14 focused tests passed in 5.61 seconds. They reproduced the v1 key, inspected the v2 Groq payload with a mock transport, compared masked subtask and dependency contents, and verified isolated synthetic sensitivity output and refusal to reuse its cache. A merger regression rejected mixed-format inputs.

In the isolated checkout, `make lint` passed Ruff and formatting on 154 files, strict mypy on 73 source files, ESLint and TypeScript. `make test` passed 444 backend tests in 109.41 seconds and 50 frontend tests in 23.06 seconds. These checks preceded the owner-run sensitivity observation.

Before and after verification, the ordered path-and-content fingerprint for all 47 files under the original campaign's `.cache/memory-evaluation/` was `2e1bbf01830311c8580c25c8c1b532e1fb1ca7a664ea4b0cb02b0d691b22bd35`. This included all 31 cached responses, both arm databases and their workspace files. The two original report hashes also matched before and after verification.

## Accepted v2 sensitivity observation and dev-phase closure

On December 2, 2026, the owner accepted the single comparison-only v2 result recorded at `2026-12-02T17:24:24.349271Z`. The sensitivity checkout was pinned to `788fcd57668155cabb199d26cfa123d5b902f980` with clean evaluation inputs. The source pair traces to `f5f9c38b2c1a36cc33f78c1cb0662ef9df870979`.

| Measure | Accepted result |
|---|---|
| Comparative Judge verdict | PASS |
| Judge | Groq `openai/gpt-oss-120b`, temperature 0 |
| Cached response | False |
| Observed tokens | 996 input, 346 output, 1,342 total |
| Notional cost | USD 0.000357 |
| Comparison latency | 1.859 seconds |

The Judge credited the memory-on plan with applying the lesson about pricing mixed bundles and single tickets for leftover rides. It judged that the plan covered the same calculations and outputs as the memory-off plan and was at least as good. This single observation supports the v2 format. General Judge accuracy and the cause of the original inconsistent reason remain undetermined.

The original dev pair retains memory hit **1/1**, plan uplift **0/1**, OFF scenario **FAIL** and ON scenario **PASS**. The sensitivity PASS is a separate observation outside the original uplift denominator.

### Sensitivity evidence verification

Commit `716c705f53de31f0c32d77edcd7698583bc6c4e2` preserves the two sensitivity reports byte-for-byte.

| Report | SHA-256 |
|---|---|
| [Sensitivity JSON](../reports/sensitivity/20261202T172424349271Z_memory_sensitivity.json) | `d5851606c7db3d200d91d2f0e326749f4297bf391a40d33d45a95a8a4f8d2619` |
| [Sensitivity Markdown](../reports/sensitivity/20261202T172424349271Z_memory_sensitivity.md) | `728f084d11babfbd4e610a96635069f4b5ed608cf1f0f178d080789f60e2ae47` |

Both source report hashes matched across the original campaign, the sensitivity checkout and the committed Git blobs. Hashing the pinned inputs reproduced the full frozen package digest `847d890bded9de0c846b326fe0b5978cd7ed418abefc0c15f430796ad51bd922` and task dataset digest `a9088dcc506c5842ddd4721e70cba56875ffb4ae7091e19a96bc07530b810250`. Offline reconstruction reproduced the v2 format digest and request key above from the pinned builder, original masked plans, frozen lesson and planning-request evidence.

The sensitivity checkout's isolated cache contained one entry at `.cache/memory-sensitivity/<request-key>/<request-key>.json`, with SHA-256 `33428e2de7aca5be4452e1e478b0a9c128afcb2da4d2cfa15be024901fe563db`. Its verdict, reason and token counts matched the report. The pinned pricing table reproduced the notional cost. The original campaign's 47-file fingerprint matched the earlier verification, including all 31 cache entries, both arm databases and workspace files.

The compatible v2 dev pair remeasurement and single final held-out split remain pending at the final execution revision under T12-D.
