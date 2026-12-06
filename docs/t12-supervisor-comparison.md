# T12-D controlled dev comparison

Status: prepared for owner review. Supervisor v2 is the production default. Each live window needs separate owner authorization and confirmed provider quota. The two runs answer whether the approved confidence wording changes behavior on the same 12 dev goals. Historical runs supply context only.

## Prepare the two arms

Run each line in Windows PowerShell 5.1 from the main checkout. The execution revision below pins both prompts, code, lockfile and evaluation inputs. Keep the two report directories and caches for audit. Worktrees share Git objects and use independent evaluation state. The existing Python environment and local embedding model weights can be shared read-only.

```powershell
$repo = (git rev-parse --show-toplevel).Trim()
$rev = '7fc151abd5f7e013bbbe4c696a7cd33e2d099ca5'
$py = (Resolve-Path (Join-Path $repo '.venv/Scripts/python.exe')).Path.Replace('\','/')
$dotenv = (Resolve-Path (Join-Path $repo '.env')).Path.Replace('\','/')
$arms = @{}; foreach ($v in @('v2','v3')) { $arms[$v] = Join-Path (Split-Path $repo -Parent) ("conductor-dev-" + $rev.Substring(0,12) + "-" + $v); if (Test-Path -LiteralPath $arms[$v]) { throw 'Existing checkout: inspect before proceeding' } }
foreach ($v in @('v2','v3')) { git -C $repo worktree add --detach $arms[$v] $rev; if ($LASTEXITCODE) { throw 'Checkout failed' } }
```

For the first window set `$v = 'v2'`. After owner review and fresh quota confirmation set `$v = 'v3'` and repeat the commands starting at `Set-Location`. Close this PowerShell session when finished to clear the process overrides.

```powershell
$v = 'v2'
Set-Location -LiteralPath $arms[$v]
if ((git rev-parse HEAD).Trim() -ne $rev -or (git status --porcelain) -or (Test-Path -LiteralPath '.cache') -or (Test-Path -LiteralPath '.env')) { throw 'Expected a clean pinned checkout with empty evaluation state' }
$env:SUPERVISOR_PROMPT_VERSION=$v; $env:LLM_PROVIDER='gemini'; $env:GEMINI_MODEL='gemini-3.5-flash-lite'; $env:GROQ_MODEL='openai/gpt-oss-120b'; $env:EVAL_MODE='live'; $env:TOOLS_MODE='fixture'; $env:GEMINI_RPM='15'; $env:GROQ_RPM='5'; $env:PYTHONDONTWRITEBYTECODE='1'
uv run --offline --no-project --env-file "$dotenv" "$py" -B -c "import os; from pathlib import Path; from eval.common import report_configuration; from eval.data import ROOT; from eval.run_tasks import task_dataset_paths; from conductor.config.settings import Settings; s=Settings(); c=report_configuration(s,task_dataset_paths()); assert ROOT==Path.cwd() and not os.getenv('CONDUCTOR_EVAL_ARGS') and c['prompt_versions']['supervisor']==os.environ['SUPERVISOR_PROMPT_VERSION'] and c['dataset_sha256']=='a9088dcc506c5842ddd4721e70cba56875ffb4ae7091e19a96bc07530b810250'; assert c['settings']==report_configuration(Settings.model_construct(),[])['settings'] and c['agent']==['gemini','gemini-3.5-flash-lite'] and c['judge']==['groq','openai/gpt-oss-120b'] and (s.eval_mode,s.tools_mode,s.gemini_rpm,s.groq_rpm)==('live','fixture',15,5) and s.gemini_api_key and s.groq_api_key; print(c['prompt_versions'],c['supervisor_prompt_sha256'])"; if ($LASTEXITCODE) { throw 'Configuration mismatch' }
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_tasks --split dev --repeat 1 --dry-run; if ($LASTEXITCODE) { throw 'Preflight failed' }
```

The digest is over the UTF-8 prompt text with LF newlines, including its final newline. Expected v2 is `a71ef88f3a0e05db3da10989e82aa39cb63c0f3a19851db93bfd610a587311aa` and v3 is `a96940dd35d4c70033516953ed8eb83c07554b07d57fe09c1a9f4c36d57ffaa5`. Judge v1 uses temperature zero. Both arms use frozen per-case memory flags and seeds, relevance 0.3 and plan confidence threshold 0.60.

## Authorized live window only

Confirm the expected cold-cache estimate of 300 Gemini and 14 Groq requests for each arm and dashboard headroom for approximately 750,000 and 28,000 tokens respectively. These are estimates with retry allowance. Keep both arms within free-tier limits, using different quota days as needed. Run exactly once in the selected arm. Monitor provider failures and throttling. Preserve partial evidence on interruption.

```powershell
if ((Test-Path -LiteralPath '.cache/eval-calls') -or (Test-Path -LiteralPath '.cache/eval-runs')) { throw 'This arm already has evaluation state. Preserve and inspect it.' }
uv run --offline --no-project --env-file "$dotenv" "$py" -B -m eval.run_tasks --split dev --repeat 1
```

Exit 2 can indicate measured failures. Retain every row. Preserve the new timestamped task JSON and Markdown, hashes, cache, task SQLite snapshots, workspaces and memory data in that checkout. The runner creates its cache under `.cache/eval-calls` and per-task state under a fresh `.cache/eval-runs` directory. Copying credentials, caches or state between arms would invalidate the procedure.

## Paired review

Verify both reports have the pinned Git revision, clean evaluation inputs, identical ordered 12 dev IDs, repeat index 0 for every row, and identical settings other than the Supervisor version and digest. Cross-check the plan-node trace prompt versions. Report in-arm hits, billable calls, estimated or missing usage and fresh live timing separately. Preserve Judge verdicts and scenario failures. Compare by goal ID, without pooling the two arms or adding historical observations.

Report low-confidence recall among two expected positives, precision among predicted plan escalations and false positives among ten expected negatives. Give counts, 95% Wilson intervals, paired transitions, confidence scores, overall success, first/final plan validity, tool accuracy, sensitive authorization and privacy counts, cost by agent, and mean/p50/p95 active duration and notional cost. Apply the predeclared adoption and rollback criteria. Adoption requires owner review, a recall gain of at least five percentage points, defined precision, no increase in unnecessary low-confidence approvals, correct approvals for applicable sensitive actions, zero recorded unauthorized executions or privacy hits, and passing required offline tests. The soft gates allow at most five percentage points of adverse rate change and 15% relative regression in p95 cost or duration. Retain v2 when a gate fails or evidence is inconclusive. Owner review precedes any production adoption, compatible final-revision memory measurement or final held-out window. [Paired results and owner decision](../reports/supervisor-comparison/comparison.md)
