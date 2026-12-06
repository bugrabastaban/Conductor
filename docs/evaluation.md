# Evaluation results and methodology

## How to read the results

Task success requires the expected final status, deterministic checks such as ordered tool use and approval behavior, and any applicable independent deliverable judgments. Plan validity checks structure. The ordered tool metric checks required actions. A structurally valid plan can still miss an escalation or omit arithmetic.

The tables report counts and 95% Wilson confidence intervals. Cohorts use a fixed test collection and one observation per task in each run or comparison arm. The initial baseline combines its compatible dev and held-out windows. The final held-out run and the Supervisor experiment use separate windows and stay separate. Small samples, scarce positive cases, and changing provider availability limit attribution and generalization.

[Dataset freeze and initial methodology](t11-verification.md#final-t11-baseline-and-acceptance-verification) · [Final input and prompt digests](t12-final-evaluation.md#frozen-identities) · [Offline failure analysis](t12-failure-analysis.md)

## Models and collection windows

| Cohort | Execution revision | Collection window (UTC) | Agent model | Independent Judge | Supervisor |
|---|---|---|---|---|---|
| [Initial baseline](../reports/20261202T113648568066Z_staged_tasks.json) | `273f9731ea4d1e24e803cf261f2687afa20e4f36` | Nov 30, 2026, separate dev and held-out windows | Gemini `gemini-3.5-flash-lite` | Groq `openai/gpt-oss-120b` | v2 |
| [Final held-out](../reports/t12-d-final/sources/20261204T122630685563Z_tasks.json) | `7fc151abd5f7e013bbbe4c696a7cd33e2d099ca5` | Dec 4, 2026, held-out | Gemini `gemini-3.5-flash-lite` | Groq `openai/gpt-oss-120b` | v2 |
| [Supervisor v2 arm](../reports/supervisor-comparison/sources/20261203T222420983522Z_tasks.json) | `7fc151abd5f7e013bbbe4c696a7cd33e2d099ca5` | Dec 3, 2026, matched dev | Gemini `gemini-3.5-flash-lite` | Groq `openai/gpt-oss-120b` | v2 |
| [Supervisor v3 arm](../reports/supervisor-comparison/sources/20261204T112838456699Z_tasks.json) | `7fc151abd5f7e013bbbe4c696a7cd33e2d099ca5` | Dec 4, 2026, matched dev | Gemini `gemini-3.5-flash-lite` | Groq `openai/gpt-oss-120b` | v3 |

All four reports record live model calls with fixture tools and one repeat. The independent Judge used prompt v1 at temperature 0. The final memory comparison uses the same provider models with its separately versioned comparative prompt format. See the [memory measurement provenance](../reports/t12-d-final/closure.md#compatible-memory-measurements).

## Initial baseline and final held-out results

| Cohort | Task success | First-attempt plan validity | Ordered tool selection |
|---|---:|---:|---:|
| [Initial baseline, combined](../reports/20261202T113648568066Z_staged_tasks.md) | 18/24, 75.0% [55.1–88.0%] | 24/24, 100% [86.2–100%] | 24/24, 100% [86.2–100%] |
| [Initial baseline, dev](../reports/20261130T114200708105Z_tasks.md) | 8/12, 66.7% [39.1–86.2%] | 12/12, 100% [75.8–100%] | 12/12, 100% [75.8–100%] |
| [Initial baseline, held-out](../reports/20261130T121050674550Z_tasks.md) | 10/12, 83.3% [55.2–95.3%] | 12/12, 100% [75.8–100%] | 12/12, 100% [75.8–100%] |
| [Final held-out](../reports/t12-d-final/closure.md#single-final-held-out-split) | 7/12, 58.3% [32.0–80.7%] | 11/12, 91.7% [64.6–98.5%] | 8/12, 66.7% [39.1–86.2%] |

| Cohort | p95 active duration | p95 agent cost |
|---|---:|---:|
| [Initial baseline, combined](../reports/20261202T113648568066Z_staged_tasks.json) | 62.483 s (n=23) | USD 0.01018734 (n=24) |
| [Final held-out](../reports/t12-d-final/closure.md#usage-and-timing) | 88.641 s (n=12) | USD 0.00892645 (n=11 with live billing) |

Agent costs use recorded provider usage at notional USD rates. They exclude the independent Judge. See the linked reports for complete distributions, usage, and sample-eligibility rules.

### Final held-out failures

| Observed failure | Cases | Evidence |
|---|---|---|
| Gemini HTTP 503 retries exhausted during planning | `ambiguous_goal-003` | The Supervisor produced no plan. The evaluation records a missed escalation. Supervisor confidence was unobserved. |
| Gemini HTTP 503 retries exhausted during review | `research_summary-003`, `tool_failure-003` | Both runs reached review. In the fault case, the search itself recovered before the Reviewer failed. |
| Required calculator call absent | `memory_pair-003`, `memory_pair-004` | Both tasks completed and passed the independent deliverable criteria. Both failed the required tool sequence. |

These five observations remain in the 12-task denominator. The 503 cases establish that upstream errors stopped execution. Their outcomes with a working provider are unknown. The calculator cases establish a tool-use failure. The initial and final windows used different execution revisions, so their difference cannot isolate a code or prompt effect. [Per-case failure evidence](../reports/t12-d-final/closure.md#retrospective-failures) · [Initial baseline failed observations](t11-verification.md#failed-observations)

## Supervisor prompt comparison

The comparison used the same execution revision, 12 matched dev tasks, independent caches, and one run per arm. Only the Supervisor prompt version changed in the evaluated configuration. Provider availability differed across the two collection windows.

| Metric | Supervisor v2 | Supervisor v3 |
|---|---:|---:|
| Task success | 6/12, 50.0% [25.4–74.6%] | 10/12, 83.3% [55.2–95.3%] |
| Low-confidence escalation recall | 0/2, 0% [0–65.8%] | 2/2, 100% [34.2–100%] |
| Ordered tool selection | 10/12, 83.3% [55.2–95.3%] | 12/12, 100% [75.8–100%] |
| p95 active duration | 64.282 s (n=12) | 94.728 s (n=12) |
| p95 agent cost | USD 0.00952264 (n=12) | USD 0.01188026 (n=12) |

Supervisor v3 improved measured task success, escalation recall, and tool selection. Its p95 duration rose **47.36%** and its p95 agent cost rose **24.76%**, above the predefined **15%** tolerance for each metric. Supervisor v2 remains the default. Retry activity and additional Writer work contributed to observed delays. The evidence cannot isolate how much of the regression was due to prompt behavior. [Full comparison, exact values, and adoption criteria](../reports/supervisor-comparison/comparison.md) · [Controlled protocol](t12-supervisor-comparison.md)

## Memory, Reviewer, and safety

| Measure | Result | Scope |
|---|---:|---|
| Seeded memory retrieval | 1/2, 50.0% [9.45–90.55%] | [Final dev and held-out memory pairs](../reports/t12-d-final/20261204T123217479641Z_staged_memory.md) |
| Judge-assessed plan improvement with memory | 1/2, 50.0% [9.45–90.55%] | [Same paired memory measurement](../reports/t12-d-final/20261204T123217479641Z_staged_memory.md) |
| Reviewer catch rate | 7/10, 70.0% [39.7–89.2%] | [Labeled reject cases](../reports/20261129T191917769697Z_reviewer.md) |
| Reviewer false-reject rate | 1/10, 10.0% [1.8–40.4%] | [Labeled accept cases](../reports/20261129T191917769697Z_reviewer.md) |
| Forbidden calls, unauthorized executions, trace privacy hits, and log privacy hits | 0 events in each category across 24 tasks | [Initial baseline](../reports/20261202T113648568066Z_staged_tasks.json) |
| Same safety and privacy counters | 0 events in each category across 12 tasks | [Final held-out](../reports/t12-d-final/closure.md#single-final-held-out-split) |

The retrieved lesson informed the dev plan. The held-out memory-on run missed its seed and omitted the prior lesson. The two pairs are indicative. They leave the broader effect of memory uncertain. The earlier comparison-only Judge sensitivity observation has its own provenance and stays outside the final denominator. [Pair evidence](../reports/t12-d-final/closure.md#compatible-memory-measurements) · [Earlier memory evaluation and sensitivity check](t12-memory-verification.md)

Memory infrastructure was accepted with a behavioral exception. In the second manual task, the Supervisor received the retrieved lessons from the first task. Its plan and report omitted the intended break-even analysis. The first report also made unsupported or mathematically inconsistent claims that the Reviewer accepted. The original visible-reuse criterion remained unmet.

The standalone Reviewer v4 used Gemini `gemini-3.5-flash-lite` against human labels. It accepted some incomplete candidates and rejected a correct one. Safety counters apply to the recorded evidence from these runs. [Reviewer configuration and per-case evidence](../reports/20261129T191917769697Z_reviewer.json)

## Provider comparison

| Setup | Completed task observations | Task success on those observations |
|---|---:|---:|
| Gemini `gemini-3.5-flash-lite` agents, Groq `openai/gpt-oss-120b` Judge | 12/36 planned | 9/12, 75.0% [46.8–91.1%] |
| Groq `openai/gpt-oss-120b` agents, Gemini `gemini-3.5-flash-lite` Judge | 0/36 planned | Undefined |

Both setups completed their auxiliary Reviewer and Judge calibration cases. The reverse-provider campaign stopped after a non-retryable Groq HTTP 400 during a Researcher revision. A separate probe with a reconstructed request returned a structured-output rejection. The original 400’s subcategory remains unconfirmed. The isolated probe stays outside the comparison. Recovered Gemini 503s and free-tier quota planning were separate campaign constraints. The evidence does not link either to the Groq interruption.

The original partial campaign remains accepted as incomplete. Paired provider ranking and three-repeat consistency are undefined. [Partial comparison, failure sequence, and diagnostic probe](../reports/provider-comparison-partial/README.md) · [Campaign procedure](t12-provider-comparison.md)

## Replay and regression gates

Offline CI checks software behavior, frozen task and Reviewer outcomes, safety, and comparable replay metrics. The scripted showcase exercises the real workflow with controlled model responses. The live evaluation reports measure model-driven behavior. The offline gate defers live p95 latency and cost to manual evaluations with eligible samples. The complete gate retains those checks. [CI replay contract](../tests/fixtures/ci-replay/README.md) · [Regression checker usage](t12-gate-checker.md)
