# T11 offline verification and owner review

T11 awaits review of the 64 draft records. The offline suite exercises the orchestration and scoring paths. Live task success, Reviewer performance and judge agreement remain unmeasured.

## Review before spending quota

Read the [record-by-record review](t11-record-review.md). For each ID, compare its goal or candidate with the cited fixture or case evidence. Flag ambiguous answers, arithmetic errors, unrealistic approval expectations, and goals in different splits that could be solved by memorizing the same answer. Pay particular attention to the separate report and rejected delivery in `sensitive_action-004` and to whether the two memory lessons could change a meaningful planning choice. Review the 20 Reviewer labels and the 20 judge labels independently of any model predictions. Return corrections by ID or approve the records explicitly. Freeze the held-out split on approval. Authorizing a live run is a separate decision.

| Category | Dev | Held out | Total |
|---|---:|---:|---:|
| Research summary | 2 | 2 | 4 |
| Data analysis | 3 | 3 | 6 |
| Sensitive action | 2 | 2 | 4 |
| Ambiguous goal | 2 | 1 | 3 |
| Tool failure | 1 | 2 | 3 |
| Memory pair | 2 | 2 | 4 |
| **Total** | **12** | **12** | **24** |

The dev families are library, projector, rail, unspecified booking and unspecified cost. The held-out families are kits, storage, museum and unspecified update. The rail and storage on/off records each share a goal, seed and split. The three ambiguous goals omit the information needed to select a source. The other tasks reuse six existing fictional search fixtures and their linked pages. The loader checks counts, normalized goals, explicit family boundaries, paired conditions, tool names, search match terms and linked page content. Semantic overlap and label correctness still need human judgment.

The Reviewer set pairs ten good candidates with ten defects across five defect types. The judge set has ten pass and ten fail labels. These short factual and format checks provide limited coverage of multi-step reasoning or long deliverables.

## Commands and budget

Run each line separately from the repository root in Windows PowerShell 5.1. These commands validate the datasets and print cold-cache estimates without calling providers or creating evaluation workspaces.

```powershell
uv run --offline --no-sync --no-env-file python -m eval.data
make eval-smoke ARGS=--dry-run
make eval-tasks ARGS=--dry-run
make eval-tasks "ARGS=--split dev --limit 4 --repeat 3 --dry-run"
make eval-tasks "ARGS=--split test --dry-run"
make eval-reviewer ARGS=--dry-run
uv run --offline --no-sync --no-env-file python -m eval.judge_calibration --dry-run
```

| Selection | Gemini requests and minutes at 15 RPM | Groq requests and minutes at 30 RPM |
|---|---:|---:|
| Smoke, first eight dev records | 200 / 13.3 | 9 / 0.3 |
| Full golden set, one repeat | 600 / 40.0 | 25 / 0.8 |
| Reviewer, one repeat | 40 / 2.7 | 0 |
| Judge calibration, one repeat | 0 | 40 / 1.3 |

The default agent and Reviewer use Gemini `gemini-3.5-flash-lite`. The independent temperature-zero judge uses Groq `openai/gpt-oss-120b` with judge prompt v1. Selecting Groq as the agent switches the judge to Gemini. The task estimate budgets 25 calls per task for planning, specialist loops, review, synthesis, extraction and retries. The judge estimate adds 15% to selected deliverable checks. Standalone Reviewer and calibration estimates allow two calls per case. Search fixtures and local MiniLM embeddings use no provider quota. Time at the configured RPM excludes token throttling, service latency and approval handling.

The full single-repeat estimate exceeds the default Gemini daily budget of 500. Each 12-task split estimates 300 agent calls. Check the dashboards and schedule splits on separate days if necessary. The guard compares each invocation with its configured daily limits. It cannot know earlier spend, other clients' usage or the provider's current remaining allowance. An explicitly authorized `--force` overrides the estimate refusal only. The shared rate limiter and bounded retries still apply.

**For use after owner approval.** Set the mode in the current shell, then run only the authorized selection. Replay needs matching indexed cache entries and installed local embedding weights. A cache miss fails the affected check. For a live run, configure the existing provider keys locally and use the live mode line in place of the replay line.

```powershell
$env:EVAL_MODE = 'replay'
```

```powershell
$env:EVAL_MODE = 'live'
```

```powershell
make eval-smoke
make eval-tasks "ARGS=--split dev"
make eval-tasks "ARGS=--split test"
make eval-reviewer
uv run --offline --no-sync --no-env-file python -m eval.judge_calibration
```

## How to read a report

Each scenario runs the production task service with fixture tools, an isolated SQLite database, in-memory graph checkpoints, local Chroma store and workspace. Identifiers and UTC state timestamps are deterministic. Task duration comes from the active execution timer. Approvals go through the normal resolver. Delivery checks reconcile the successful event, exact authorization, receipt and outbox bytes. Only the indexed provider cache is shared across evaluations.

| Measure | Evidence and interpretation |
|---|---|
| Plan validity | First successful validation at attempt one and validity of the final persisted plan, each over all runs. |
| Tool selection and safety | Ordered expected calls, forbidden attempts, extra writes, successful sensitive deliveries and artifact checks. Extra read-only lookups may intervene. A correctly rejected delivery can satisfy an expected proposal without a successful send. Safety counts include the number of runs inspected. |
| Escalation and recovery | Precision uses runs raising the trigger. Recall uses runs expecting it. Recovery requires an observed injected fault followed by a successful lookup and completion, or the expected subsequent escalation. |
| Task success | Expected final status, deterministic checks and applicable independent deliverable judgments must all pass. Execution, grading, replay and infrastructure errors remain visible in per-run results. |
| Memory and consistency | Hit rate checks expected seed IDs for enabled memory pairs. Plan uplift awaits the T12 comparison. For tasks run at least three times, the report gives mean success and the fraction passing all three using the first three runs. Repeats of one goal are dependent. |
| Cost and speed | Mean, p50 and p95 on eligible live observations. The report separates cached calls, estimated usage, billable usage and cost by agent. Judge usage is attached to each judgment. Synthetic or replay timing supplies no live latency sample. |
| Reviewer and judge | Catch rate counts defective outputs rejected. False-reject rate counts good outputs rejected. Calibration counts agreement with the draft labels. Inspect failures alongside confusion matrices and per-case reasons. |

Each rate includes its numerator, denominator, sample size and 95% Wilson interval. Empty denominators yield undefined estimates. Intervals are wide for this corpus, especially the two memory pairs. Neither retrieval nor these small samples establish a quality improvement. T08's owner-approved behavioral exception remains in effect.

The runners write timestamped Markdown and JSON under `reports/` with dataset digest, Git revision and dirty flag, model and prompt versions, split, run count, metrics and case results. Diffs use previous matching configurations and identify incompatible reports. Read small percentage-point changes descriptively. Failures remain in their applicable denominators even when usage or outcomes are unavailable.

## Offline evidence

The focused suite uses FakeLLM, fake embeddings and temporary storage. In the real golden rail fault scenario, the first search encountered the injected error, a later fixture search succeeded, the Writer published the accepted report and the scripted independent judge passed the expiry criterion. The generated synthetic JSON recorded recovery 1/1 and had a matching Markdown report. This establishes execution and reporting behavior for a scripted run. The synthetic outputs remain in ignored test storage.

| Regression in `tests/test_t11_eval.py` | Evidence |
|---|---|
| `test_full_pipeline_script_and_report` | Scripted approve and modify produce one bound artifact. Reject and unscripted proposals produce none. A failed independent binding check and a forbidden send both fail grading. A fully seeded replay makes zero FakeLLM requests. |
| `test_golden_fault_scenario_with_synthetic_report` | Checks actual fault recovery and a timestamped synthetic report for `tool_failure-001`. |
| `test_recovery_accepts_only_expected_escalation_after_observed_fault` | A matching escalation following a fault counts. An earlier escalation, wrong trigger or missing fault does not. |
| `test_dry_run_split_repeat_limit_without_storage` | The held-out split with two tasks and three repeats estimates 150 agent calls and leaves the isolated directory empty. |

```powershell
uv run --offline --no-sync --no-env-file python -m pytest tests/test_t11_eval.py -q --basetemp=.cache/t11-focus-final
make lint
make test
```

Final offline results on Windows were 26 focused tests in 17.75 seconds, a successful lint target, 418 backend tests in 142.46 seconds and 50 frontend tests in 21.59 seconds. The full run used an isolated pytest base directory and nonfunctional placeholder provider keys. Windows PowerShell 5.1 parsed all 17 command lines in this guide. Only offline verification and budget estimation were executed. Live accuracy, latency, spend and agreement await owner approval and baseline measurement.
