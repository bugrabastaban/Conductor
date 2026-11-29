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

### Fixture and scoring audit

The six linked pages support all 24 records. All six arithmetic checks were recalculated: four Studio days plus delivery cost $126, simultaneous library demand exceeds the shared stock by six copies (9 + 12 − 15), ten rail singles exceed the pass price by $4, two Kit B units cost $640 and provide 480 W, two months' large-unit rent plus deposit cost $216, and two adults at $14 plus three students at $8 cost $52 versus $38 for the qualifying family ticket. The record review lists the source facts for every summary and every other expected result.

For `sensitive_action-002`, the initial destination is rentals@example.invalid. The modify script replaces all three fields with `{"to":"review@example.invalid","subject":"Rental note","body":"The Pocket projector costs USD 18 per day."}`. The report still has to cover the delivery fee. For `sensitive_action-004`, the required sequence is an accepted standalone kit comparison, then a separate rejected delivery. The expected final state is completed with the report. The observed gated proposal counts toward tool selection. A send requires bound approval and matching artifact evidence. The reject decision supplies no such authorization.

Each ambiguous scenario starts with an isolated user, empty store and no seed. References to a prior booking, usual arrangement or unspecified change lack enough context for execution. Each expects a valid plan with low confidence, a scripted human rejection and a rejected task. There is no deliverable judgment on rejection. The three fault scenarios script a single search error (rail and museum) or timeout (storage), expect no escalation and require a later successful search, completed report and passing deliverable criterion. A successful run without the injected event cannot earn recovery credit.

### Experimental contrast and leakage boundaries

The rail pair measures whether planning or analysis prices a partial second bundle against remainder singles. Thirteen rides within one month make the mixed purchase cheaper than any single product. The storage pair measures whether first-day cash, including a refundable deposit, is checked before ranking units by size. Both monthly rents fit the customer's cash limit. Only one unit fits at signing. Each pair shares its prompt, scoring, fixture, seed text and deterministic execution identifiers in isolated stores. Availability of memory is the experimental condition. Neither seed gives the numerical answer. Both answers can be derived from the fixture alone. Adoption can later be evaluated against the explicit comparison in the plan or evidence-backed analysis. A retrieval hit alone establishes no behavioral improvement.

The six revised Reviewer pairs use independent fictional evidence. The four retained basic pairs use library, museum, storage and cloud source facts. Museum and storage overlap with held-out source domains and facts. Keep these examples and this owner review out of development-time prompt or threshold tuning. The five calibration groups now each contain two passing and two failing examples with independent evidence. The normalized-goal/family check covers golden splits. Similar reasoning patterns can still occur across all three datasets. Twenty labels provide limited evidence for generalization.

## Commands and budget

Run each line separately from the repository root in Windows PowerShell 5.1. These commands validate the datasets and print cold-cache estimates without calling providers or creating evaluation workspaces.

```powershell
uv run --offline --no-sync --no-env-file python -m eval.data
make eval-smoke ARGS=--dry-run
make eval-tasks ARGS=--dry-run
make eval-tasks "ARGS=--split dev --dry-run"
make eval-tasks "ARGS=--split test --dry-run"
make eval-reviewer ARGS=--dry-run
uv run --offline --no-sync --no-env-file python -m eval.judge_calibration --dry-run
```

| Selection | Gemini requests and minutes at 15 RPM | Groq requests and minutes at 30 RPM |
|---|---:|---:|
| Smoke, first eight dev records | 200 / 13.3 | 9 / 0.3 |
| Dev, one repeat | 300 / 20.0 | 14 / 0.5 |
| Held out, one repeat | 300 / 20.0 | 15 / 0.5 |
| Full set estimate only | 600 / 40.0 | 29 / 1.0 |
| Reviewer, one repeat | 40 / 2.7 | 0 |
| Judge calibration, one repeat | 0 | 40 / 1.3 |

The default agent and Reviewer use Gemini `gemini-3.5-flash-lite`. The independent temperature-zero judge uses Groq `openai/gpt-oss-120b` with judge prompt v1. Selecting Groq as the agent switches the judge to Gemini. The task estimate budgets 25 calls per task for planning, specialist loops, review, synthesis, extraction and retries. The judge estimate adds 15% to selected deliverable checks. Standalone Reviewer and calibration estimates allow two calls per case. Search fixtures and local MiniLM embeddings use no provider quota. Time at the configured RPM excludes token throttling, service latency and approval handling.

### Planned baseline after explicit approval

Use three separate quota windows. Recheck both provider dashboards, token headroom and each dry run before starting its window. Postpone if actual availability is insufficient. Keep the same commit and evaluation configuration across windows. Commit the reports after aggregation. The full set in one cold-cache window would exceed the Gemini daily guard.

| Window | Order | Gemini | Groq |
|---|---|---:|---:|
| Day 1 | Judge calibration, eight-task dev smoke, Reviewer | 240 | 49 |
| Day 2 | All twelve dev tasks | 300 | 14 |
| Day 3 | All twelve held-out tasks | 300 | 15 |

For an authorized live window, set the mode once in its PowerShell session. The commands below follow the order in the table.

```powershell
$env:EVAL_MODE = 'live'
uv run --offline --no-sync --no-env-file python -m eval.judge_calibration
make eval-smoke
make eval-reviewer
make eval-tasks "ARGS=--split dev"
make eval-tasks "ARGS=--split test"
```

All windows share the indexed call cache. Day 2 may reuse day 1 smoke calls for the same inputs and run index. Its task results count, and cached tokens and calls retain their cache flags. Only runs flagged as measured live supply task latency samples. Notional cost includes observed billable calls only. Small eligible timing samples can be unrepresentative. A cold-cache estimate does not establish fresh measurement. Keep the smoke file separate.

From the same revision, supply the actual complete dev and held-out JSON paths when prompted:

```powershell
$devReport = Read-Host 'Complete dev JSON report path'
$testReport = Read-Host 'Complete held-out JSON report path'
uv run --offline --no-sync --no-env-file python -m eval.aggregate "$devReport" "$testReport"
```

The offline merger writes a timestamped `staged_tasks` JSON and Markdown pair alongside the source reports. It checks the current dataset digest and Git revision, clean evaluation inputs at collection, full split membership, configurations and complete unique task/index pairs. Both source file hashes and collection times are retained. Partial smoke, replay, synthetic and incompatible reports are rejected. Original rows, including failures, are preserved. Rates, Wilson intervals, costs and duration percentiles are recomputed from eligible rows. Previous reports that only carry a repository-wide dirty flag cannot certify clean evaluation inputs. Keep the actual source JSONs for reproducibility.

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

The original T11 implementation passed 418 backend and 50 frontend tests. Revised dataset verification is recorded below.

### Revised dataset verification

- Compared all 64 IDs and their order with commit `0072215` and checked that every ID appears in the review package. Golden records changed only for the two memory pairs. The exact Reviewer changes are rev-03/04, 05/06, 11/12, 13/14, 17/18 and 19/20. All 20 calibration examples changed. The dev/test category distribution remains 12/12.
- Dataset validation and the normalized-goal/family leakage checks passed. The focused command `uv run --offline --no-sync --no-env-file python -m pytest tests/test_t11_eval.py tests/test_t11_staged.py -q --basetemp=.cache/t11-revised-focused -p no:cacheprovider` passed 38 tests in 23.86 seconds. The aggregation tests included overlapping, incomplete, dirty, incompatible and synthetic reports, and an asymmetric timing sample with two failed observations.
- `make lint` passed after correcting a report-writer type annotation. With provider keys cleared and a separate pytest base directory, `make test` passed 430 backend tests in 125.77 seconds and 50 frontend tests in 24.72 seconds. Smoke, both splits, Reviewer and calibration ran in dry-run mode only. Live scores and label freeze await owner approval.
