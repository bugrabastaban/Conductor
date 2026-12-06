# Final T12 memory and held-out windows

The owner retained Supervisor v2. V3 remains selectable for experiments. Final execution is pinned to `7fc151abd5f7e013bbbe4c696a7cd33e2d099ca5`, the revision used by the controlled comparison. It already implements explicit Supervisor provenance, the v2 comparative Judge and the integrated single-split runner. Later commits archive evidence and instructions.

## Restore each PowerShell 5.1 session

Run these single-line commands from the main checkout in a new terminal for either window. The original dotenv file is used in place. Use the two prepared checkouts below.

```powershell
$ErrorActionPreference='Stop'; $repo=(git rev-parse --show-toplevel).Trim(); $pin='7fc151abd5f7e013bbbe4c696a7cd33e2d099ca5'; $py=(Resolve-Path (Join-Path $repo '.venv/Scripts/python.exe')).Path.Replace('\','/'); $dotenv=(Resolve-Path (Join-Path $repo '.env')).Path.Replace('\','/')
$dev=Join-Path (Split-Path $repo -Parent) 'conductor-final-7fc151abd5f7-dev'; $final=Join-Path (Split-Path $repo -Parent) 'conductor-final-7fc151abd5f7-test'
$env:SUPERVISOR_PROMPT_VERSION='v2'; $env:LLM_PROVIDER='gemini'; $env:GEMINI_MODEL='gemini-3.5-flash-lite'; $env:GROQ_MODEL='openai/gpt-oss-120b'; $env:EVAL_MODE='live'; $env:TOOLS_MODE='fixture'; $env:GEMINI_RPM='15'; $env:GROQ_RPM='5'; $env:MEMORY_MIN_RELEVANCE='0.3'; $env:EMBEDDING_MODEL='all-MiniLM-L6-v2'; $env:PYTHONDONTWRITEBYTECODE='1'; $env:HF_HUB_OFFLINE='1'; Remove-Item Env:CONDUCTOR_EVAL_ARGS -ErrorAction SilentlyContinue
```

**Checkout creation, already completed.** These commands document creation at this site. On a fresh installation run them once after restoring the session. Existing directories require inspection.

```powershell
foreach ($path in @($dev,$final)) { if (Test-Path -LiteralPath $path) { throw "Destination exists. Inspect $path before creating checkouts." } }
foreach ($path in @($dev,$final)) { git clone --quiet --local --no-hardlinks --no-checkout -- "$repo" "$path"; if ($LASTEXITCODE) { throw 'Clone failed' }; git -C "$path" checkout --quiet --detach "$pin"; if ($LASTEXITCODE) { throw 'Pin failed' } }
```

## Offline preflight for both windows

This loop checks both independent detached revisions, defaults, models, frozen inputs, local MiniLM weights and all active prompt digests. The two dry-runs count required calls and exit before creating campaign state. The held-out loader reads the frozen split for its count. Do not print or inspect its contents.

```powershell
foreach ($path in @($dev,$final)) { Set-Location -LiteralPath $path; if ((git rev-parse HEAD).Trim() -ne $pin -or (git status --porcelain) -or (Test-Path .env) -or (Test-Path '.cache/memory-evaluation')) { throw 'Expected a fresh pinned checkout. Stop and inspect.' }; uv run --offline --no-project --env-file "$dotenv" "$py" -B -c "from pathlib import Path; from hashlib import sha256; from eval.common import report_configuration; from eval.data import ROOT; from eval.run_tasks import task_dataset_paths,offline_embedding; from eval.run_provider_comparison import Corpus; from eval.run_memory import format_identity; from conductor.config.settings import Settings; s=Settings(); c=report_configuration(s,task_dataset_paths()); assert ROOT==Path.cwd() and c['settings']==report_configuration(Settings.model_construct(),[])['settings'] and c['agent']==['gemini','gemini-3.5-flash-lite'] and c['judge']==['groq','openai/gpt-oss-120b'] and c['prompt_versions']==dict(supervisor='v2',researcher='v2',analyst='v1',writer='v3',reviewer='v4',memory='v1',judge='v1'); assert (s.eval_mode,s.tools_mode,s.gemini_rpm,s.groq_rpm,s.gemini_daily_call_budget,s.groq_daily_call_budget)==('live','fixture',15,5,500,1000) and c['dataset_sha256']=='a9088dcc506c5842ddd4721e70cba56875ffb4ae7091e19a96bc07530b810250'; Corpus.frozen(); offline_embedding(s.model_copy(update={'eval_mode':'replay'})); expected={'conductor/agents/prompts/supervisor_v2.md':'a71ef88f3a0e05db3da10989e82aa39cb63c0f3a19851db93bfd610a587311aa','conductor/agents/prompts/researcher_v2.md':'1a91c0e72b56903c1725f912983c89126dcd5ef95462e9ea2610ef7679224f22','conductor/agents/prompts/analyst_v1.md':'c6674c82b151ab352b833ea0cb936a0e27ac368cbfd996e51c937e08f95f709d','conductor/agents/prompts/writer_v3.md':'9dce69ea737f18c3b22b80206b3b4b62377e26db3e30fb8e8866870eb557b2a6','conductor/agents/prompts/reviewer_v4.md':'d294f2d663f54c72149fa758a7b5d578bba38ea5b571af511552fa1329e6e9fd','conductor/agents/prompts/memory_extract_v1.md':'89be9945d24812ab9187bf902f525750560d94b47b6248b5fc39e56e37e20503','eval/judge_v1.md':'8786a097715e189404ad9ae9838596e97b15846055d84275d69083c60d79ff1c','eval/memory_uplift_v1.md':'283b57697f6573373b1260342dd2753007fc6ad28db205d011870a478777f564'}; assert all(sha256(Path(p).read_text(encoding='utf8').encode()).hexdigest()==h for p,h in expected.items()); assert format_identity()['comparison_format_sha256']=='86998c3d298f2356f447d807c90f4b362c6df31034e55fbc9ece7ee1df51077d'; print(c['prompt_versions'],format_identity())"; if ($LASTEXITCODE) { throw 'Configuration check failed' }; $opts=@('--dry-run'); if ($path -eq $final) { $opts+='--final-test' }; uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_memory @opts; if ($LASTEXITCODE) { throw 'Dry-run failed' } }
```

Both preflights passed on the selected revision. Before the later held-out window the dev checkout will already contain evidence. Restore the session, select only the final checkout and run the following checks.

```powershell
Set-Location -LiteralPath $final
if ((git rev-parse HEAD).Trim() -ne $pin -or (git status --porcelain) -or (Test-Path .env) -or (Test-Path '.cache/memory-evaluation')) { throw 'Expected a fresh pinned checkout. Stop and inspect.' }
uv run --offline --no-project --env-file "$dotenv" "$py" -B -c "from pathlib import Path; from hashlib import sha256; from eval.common import report_configuration; from eval.data import ROOT; from eval.run_tasks import task_dataset_paths,offline_embedding; from eval.run_provider_comparison import Corpus; from eval.run_memory import format_identity; from conductor.config.settings import Settings; s=Settings(); c=report_configuration(s,task_dataset_paths()); assert ROOT==Path.cwd() and c['settings']==report_configuration(Settings.model_construct(),[])['settings'] and c['agent']==['gemini','gemini-3.5-flash-lite'] and c['judge']==['groq','openai/gpt-oss-120b'] and c['prompt_versions']==dict(supervisor='v2',researcher='v2',analyst='v1',writer='v3',reviewer='v4',memory='v1',judge='v1'); assert (s.eval_mode,s.tools_mode,s.gemini_rpm,s.groq_rpm,s.gemini_daily_call_budget,s.groq_daily_call_budget)==('live','fixture',15,5,500,1000) and c['dataset_sha256']=='a9088dcc506c5842ddd4721e70cba56875ffb4ae7091e19a96bc07530b810250'; Corpus.frozen(); offline_embedding(s.model_copy(update={'eval_mode':'replay'})); expected={'conductor/agents/prompts/supervisor_v2.md':'a71ef88f3a0e05db3da10989e82aa39cb63c0f3a19851db93bfd610a587311aa','conductor/agents/prompts/researcher_v2.md':'1a91c0e72b56903c1725f912983c89126dcd5ef95462e9ea2610ef7679224f22','conductor/agents/prompts/analyst_v1.md':'c6674c82b151ab352b833ea0cb936a0e27ac368cbfd996e51c937e08f95f709d','conductor/agents/prompts/writer_v3.md':'9dce69ea737f18c3b22b80206b3b4b62377e26db3e30fb8e8866870eb557b2a6','conductor/agents/prompts/reviewer_v4.md':'d294f2d663f54c72149fa758a7b5d578bba38ea5b571af511552fa1329e6e9fd','conductor/agents/prompts/memory_extract_v1.md':'89be9945d24812ab9187bf902f525750560d94b47b6248b5fc39e56e37e20503','eval/judge_v1.md':'8786a097715e189404ad9ae9838596e97b15846055d84275d69083c60d79ff1c','eval/memory_uplift_v1.md':'283b57697f6573373b1260342dd2753007fc6ad28db205d011870a478777f564'}; assert all(sha256(Path(p).read_text(encoding='utf8').encode()).hexdigest()==h for p,h in expected.items()); assert format_identity()['comparison_format_sha256']=='86998c3d298f2356f447d807c90f4b362c6df31034e55fbc9ece7ee1df51077d'; print(c['prompt_versions'],format_identity())"; if ($LASTEXITCODE) { throw 'Configuration check failed' }
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_memory --final-test --dry-run; if ($LASTEXITCODE) { throw 'Final dry-run failed' }
```

| Window | Gemini requests / token allowance | Groq requests / token allowance | Minutes at configured ceilings, Gemini / Groq |
|---|---:|---:|---:|
| Dev OFF/ON, index 0 | 50 / 125,000 | 6 / 12,000 | 3.3 / 1.2 |
| Full final split, index 0 | 300 / 750,000 | 17 / 34,000 | 20.0 / 3.4 |

The runner estimates 25 agent attempts per selected task and rounds up 1.15 times the number of deliverable criteria plus one comparative judgment. Token allowances use 2,500 Gemini or 2,000 Groq tokens per estimated attempt. The limiter admits each attempt against per-process RPM (15/5). Retries use bounded backoff, up to four total attempts and a default 120-second wait budget. Daily preflight compares the estimate with configured ceilings (500/1,000 requests). Actual accumulated requests, account balances and rolling token limits have no local hard cap in this runner. Gemini's recorded limit is 250,000 TPM with daily token quota unconfirmed. Groq's are 8,000 TPM and 200,000 TPD. Confirm remaining request and token headroom in both dashboards separately before each window. Run serially, allow the rolling window to clear and defer to another quota day if necessary.

## Frozen identities

All digests below use SHA-256 of the UTF-8 text with LF newlines. The format digest uses the pinned serialized comparison layout. Judge temperature is zero. The agent is Gemini `gemini-3.5-flash-lite`, the independent Judge is Groq `openai/gpt-oss-120b`, search is fixture-based, and embeddings use local `all-MiniLM-L6-v2`. Memory relevance is 0.3, plan confidence minimum 0.60 and Reviewer pass score 0.75.

| File or identity | SHA-256 |
|---|---|
| conductor/agents/prompts/supervisor_v2.md | `a71ef88f3a0e05db3da10989e82aa39cb63c0f3a19851db93bfd610a587311aa` |
| conductor/agents/prompts/researcher_v2.md | `1a91c0e72b56903c1725f912983c89126dcd5ef95462e9ea2610ef7679224f22` |
| conductor/agents/prompts/analyst_v1.md | `c6674c82b151ab352b833ea0cb936a0e27ac368cbfd996e51c937e08f95f709d` |
| conductor/agents/prompts/writer_v3.md | `9dce69ea737f18c3b22b80206b3b4b62377e26db3e30fb8e8866870eb557b2a6` |
| conductor/agents/prompts/reviewer_v4.md | `d294f2d663f54c72149fa758a7b5d578bba38ea5b571af511552fa1329e6e9fd` |
| conductor/agents/prompts/memory_extract_v1.md | `89be9945d24812ab9187bf902f525750560d94b47b6248b5fc39e56e37e20503` |
| eval/judge_v1.md | `8786a097715e189404ad9ae9838596e97b15846055d84275d69083c60d79ff1c` |
| eval/memory_uplift_v1.md | `283b57697f6573373b1260342dd2753007fc6ad28db205d011870a478777f564` |
| memory_comparison_v2 | `86998c3d298f2356f447d807c90f4b362c6df31034e55fbc9ece7ee1df51077d` |
| Full frozen package | `847d890bded9de0c846b326fe0b5978cd7ed418abefc0c15f430796ad51bd922` |
| Task dataset and fixtures | `a9088dcc506c5842ddd4721e70cba56875ffb4ae7091e19a96bc07530b810250` |

## Final dev memory — NOT YET AUTHORIZED

Obtain explicit dev-window approval and current quota confirmation first. Restore the session and pass the offline preflight. The two frozen dev records match on all task fields except ID. They share a fixture, seed, goal, model and index. Each task receives a separate database, memory store, workspace and cache. Both stores are seeded during fixture setup. Only the ON task enables runtime retrieval and extraction. The comparative Judge uses a third cache directory.

```powershell
Set-Location -LiteralPath $dev
if ((Resolve-Path .).Path -ne $dev -or (git rev-parse HEAD).Trim() -ne $pin -or (git status --porcelain) -or (Test-Path '.cache/memory-evaluation')) { throw 'Wrong checkout or existing state; inspect before dispatch' }; uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_memory; $runExit=$LASTEXITCODE; Write-Output "Runner exit $runExit; preserve and review the printed reports"
```

Locate the two new report files using untracked paths, excluding historical tracked reports.

```powershell
$devFiles=@(git -C $dev ls-files --others --exclude-standard -- 'reports/*_memory.json'); if ($devFiles.Count -ne 1) { throw 'Inspect dev output before continuing' }; $devJson=Join-Path $dev $devFiles[0]; Get-FileHash -LiteralPath $devJson,([IO.Path]::ChangeExtension($devJson,'md'))
```

Review the OFF record for zero retrieval events, zero extraction calls and planning requests without Past experience. On the ON record compare expected seed IDs with retrieved IDs and the seed IDs in the actual Supervisor request. Preserve a miss or missing injection as observed. Inspect both task outcomes, plans, checks, usage and active durations. Confirm fresh agent and Judge usage, comparison elapsed time, format digest and request key against the comparison cache. The request key depends on the generated plans and actual injection evidence and becomes knowable after execution. Report measured and unmeasured hit/uplift denominators, Wilson intervals, and missing usages. One dev pair is indicative only. The historical sensitivity observation retains its original provenance and denominator.

## Single final held-out window — NOT YET AUTHORIZED

After dev evidence review, obtain separate explicit held-out approval and quota confirmation. Restore the session and run the final-only preflight above. Execute the following live line once. The runner creates the split cache exclusively and runs all 12 tasks in dataset order. It derives the memory comparison from those same two paired task rows and writes a full task report plus a memory report referencing its exact hash. Do not launch a separate held-out task runner. A nonzero exit can reflect a measured failure or unavailable verdict. Preserve all outputs, stop and inspect, including after an interruption. Leave the split cache in place.

```powershell
if ((Resolve-Path .).Path -ne $final -or (git rev-parse HEAD).Trim() -ne $pin -or (git status --porcelain) -or (Test-Path '.cache/memory-evaluation')) { throw 'Wrong checkout or existing state; inspect before dispatch' }; uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_memory --final-test; $runExit=$LASTEXITCODE; Write-Output "Runner exit $runExit; preserve and review the printed reports"
```

After collection, locate both pairs and verify their hashes. To recover the dev path in a new terminal, rerun the dev report-location command above.

```powershell
$taskFiles=@(git -C $final ls-files --others --exclude-standard -- 'reports/*_tasks.json'); $memFiles=@(git -C $final ls-files --others --exclude-standard -- 'reports/*_memory.json'); if ($taskFiles.Count -ne 1 -or $memFiles.Count -ne 1) { throw 'Inspect final output before continuing' }; $taskJson=Join-Path $final $taskFiles[0]; $finalJson=Join-Path $final $memFiles[0]; Get-FileHash -LiteralPath $taskJson,([IO.Path]::ChangeExtension($taskJson,'md')),$finalJson,([IO.Path]::ChangeExtension($finalJson,'md'))
```

Offline combination after owner review requires the original task JSON adjacent to the final memory JSON. The merger checks revision, configuration, format, source digest and the two source observations. Retain all per-pair outcomes. Three-repeat consistency remains undefined.

```powershell
Set-Location -LiteralPath $final; $env:EVAL_MODE='replay'; uv run --offline --no-project --no-env-file "$py" -B -m eval.run_memory --combine "$devJson" "$finalJson"; if ($LASTEXITCODE) { throw 'Incompatible or incomplete evidence' }
```
