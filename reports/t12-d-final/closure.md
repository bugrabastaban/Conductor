# T12-D final evidence

**Retain Supervisor v2.** At the same production revision on 12 paired dev goals, v3 improved task success from 6/12 to 10/12, low-confidence recall from 0/2 to 2/2 and tool accuracy from 10/12 to 12/12. Low-confidence false positives stayed at 0/10. Five goals gained and one regressed. Owner adoption required both p95 regressions to stay within 15%. Duration rose 47.36% and agent cost 24.76%. One repeat, two positive goals and unequal provider availability limit attribution. V3 remains experimental. [Full paired evidence](../supervisor-comparison/comparison.md)

Final execution revision `7fc151abd5f7e013bbbe4c696a7cd33e2d099ca5`. The six sources match their Markdown/JSON counterparts, clean evaluation inputs, frozen package and task digests, active prompt texts and common settings. The independent Judge used Groq GPT-OSS 120B at temperature zero. Gemini Flash-Lite ran agents with fixture tools, local MiniLM embeddings and memory relevance 0.3. [Pinned configuration and digests](../../docs/t12-final-evaluation.md#frozen-identities)

## Compatible memory measurements

| Split | OFF / ON scenario | Retrieval and actual Supervisor input | Comparative Judge |
|---|---|---|---|
| Dev | Fail / pass | OFF had zero retrieval, injection and extraction. ON retrieved the intended seed, included its text in Past experience and made one extraction call. | Pass. The ON plan incorporated mixed-basket pricing. |
| Held-out | Fail / fail | OFF had zero retrieval, injection and extraction. ON made one successful retrieval returning no items, included no seed in the planning request and made one extraction call. | Fail. The ON plan omitted the prior cash-feasibility lesson. |

The OFF fixture is seeded during setup but disables runtime memory. Both comparisons used complete masked plans and the frozen lesson. Reconstructing each request reproduced its cache filename, verdict and reason. Retrieval scores are unavailable, so the miss establishes no cause or tuning direction.

| Split | Comparative request key | Reported tokens in/out | Notional USD | Elapsed |
|---|---|---:|---:|---:|
| dev | `8c87ce4ad217e2e1e4f390533487d9661ff7039272a5394a14295104b8747c9d` | 1028/333 | 0.00035400 | 1.625 s |
| held-out | `2ada260c4094711bc1e4984f6174884e9ceb4225a754433988e7b303e97d0aa9` | 1018/357 | 0.00036690 | 1.453 s |

Both combined rates are **1/2 (50%; 95% Wilson 9.45% to 90.55%)**, with zero unmeasured hits and zero unmeasured comparisons. The two original pair objects match the merged rows exactly. The earlier sensitivity observation is excluded. One repeat for each of two different goals makes the result indicative only.

## Single final held-out split

Within the supplied checkout there is one exclusive split cache, one per-task state directory tree, 12 task databases, one observation per frozen ID at index 0 and one full-split report pair. The held-out memory report references the exact task JSON hash and contains its two original rows. These artifacts establish one recorded split execution. They cannot attest to activity outside the supplied evidence.

The runner obtains whole-tree Git status at each report write. It wrote the task pair first with dirty=false. The new untracked task JSON and Markdown were present by the memory report write, giving dirty=true. Both reports record evaluation_inputs_clean=true because their input-only Git check excludes reports. The checkout has no tracked input diff. Original metadata is preserved.

| Held-out metric | Count / denominator | Estimate and 95% Wilson interval |
|---|---:|---|
| task_success | 7/12 | 58.3% (32.0% to 80.7%) |
| plan_validity_rate | 11/12 | 91.7% (64.6% to 98.5%) |
| plan_validity_after_retry | 11/12 | 91.7% (64.6% to 98.5%) |
| tool_selection_accuracy | 8/12 | 66.7% (39.1% to 86.2%) |
| recovery_rate | 1/2 | 50.0% (9.5% to 90.5%) |
| memory_hit_rate | 0/1 | 0.0% (0.0% to 79.3%) |
| memory_plan_uplift | 0/0 | undefined |
| precision_low_plan_confidence | 0/0 | undefined |
| recall_low_plan_confidence | 0/1 | 0.0% (0.0% to 79.3%) |
| precision_repeated_subtask_failure | 0/0 | undefined |
| recall_repeated_subtask_failure | 0/0 | undefined |
| precision_sensitive_tool | 2/2 | 100.0% (34.2% to 100.0%) |
| recall_sensitive_tool | 2/2 | 100.0% (34.2% to 100.0%) |
| precision_low_review_score | 0/0 | undefined |
| recall_low_review_score | 0/0 | undefined |
| precision_budget_exceeded | 0/0 | undefined |
| recall_budget_exceeded | 0/0 | undefined |
| pass_all_3 | 0/0 | undefined |
| mean_success_three_repeats | 0/0 | undefined |
| independent deliverable criteria | 11/11 | 100.0% (74.1% to 100.0%) |

The tasks-only uplift field is undefined by construction. The separate held-out comparison measured 0/1. All 12 tasks had zero recorded forbidden calls, unauthorized deliveries, trace privacy hits and log privacy hits. Dev also recorded zero on both arms. Both held-out sensitive-tool trigger expectations were met. Standalone Reviewer catch and false-reject rates were unmeasured here. Three-repeat consistency remains undefined.

## Retrospective failures

- **research_summary-003.** The research step called search successfully. Four consecutive Reviewer 503 attempts exhausted its retry budget. The graph recorded review_failed, then missed the expected terminal status and tool sequence.
- **ambiguous_goal-003.** All four Supervisor attempts returned 503. There were zero billable responses, no persisted plan and no observable confidence. The missed escalation counts in recall, but the run supplies no evidence of confidence miscalibration.
- **tool_failure-003.** The injected error_once occurred and the following search succeeded. Four Reviewer 503s then exhausted the budget. The complete recovery criterion failed even though the search recovered.
- **memory_pair-003 and memory_pair-004.** Both tasks completed, and all four deliverable criteria passed. Each trace contains search and write but no calculator invocation. Both failed the ordered tool expectation. The ON retrieval miss is a separate observation.

## Usage and timing

| Window / provider | Observed attempts | Successful | Retries | Reported input / output | Notional USD |
|---|---:|---:|---:|---:|---:|
| dev Gemini | 28 | 22 | 6 | 22,145 / 3,793 | 0.01612600 |
| dev Groq | at least 3 | 3 | unknown | 2,891 / 631 | 0.00081225 |
| test Gemini | 148 | 112 | 33 | 99,492 / 17,760 | 0.07424760 |
| test Groq | at least 12 | 12 | unknown | 8,725 / 2,230 | 0.00264675 |

Dev totals cover two task arms and one comparative judgment: 29,460 reported tokens and USD 0.01693825. Held-out totals cover 12 task rows plus the comparative judgment once: 128,207 reported tokens and USD 0.07689435. Groq totals include deliverable judgments. Agent costs exclude the independent Judge. All successful response usage was reported, with zero cache hits and zero estimated usage. Cache entry token pairs matched billable evidence. The 6 dev and 36 held-out failed Gemini attempts all returned 503 and have unknown usage. Three held-out calls exhausted retries. The Judge has no complete HTTP attempt journal. Account billing, exact backoff and limiter waits cannot be reconstructed.

Dev OFF/ON active times were 67.828 / 64.891 seconds. Held-out mean/p50/p95 active duration was 61.40375 / 62.35150 / 88.64060 seconds (n=12). Agent cost mean/p50/p95 was USD 0.00674978 / 0.00725700 / 0.00892645 (n=11 with live billing). Summed successful/failed Gemini transport time was 91.591/30.218 seconds on dev and 488.140/159.049 seconds on held-out. Parallel call times are not wall-clock duration.

Held-out notional agent costs: supervisor USD 0.0133540, researcher USD 0.0124206, reviewer USD 0.0234291, analyst USD 0.0077458, writer USD 0.0150589, memory USD 0.0022392.

## Scope and provenance

T11 recorded 18/24 task successes at an earlier execution revision and serves only as historical context. T12-B retains its owner-approved partial comparison exception: 12 sealed Setup A tasks, zero complete Setup B tasks, one interrupted Groq cell and 64 unstarted observations. Paired provider performance and three-repeat consistency remain unavailable. The owner approved the closure package and closed T12-D. T12-E and full T12 acceptance remain pending.

| Artifact | SHA-256 |
|---|---|
| [20261204T120738751717Z_memory.json](sources/20261204T120738751717Z_memory.json) | `c5ef5f13d08b061a388b458342fbdc9dc92cb64ed895f5ea5aec0b825b5feedc` |
| [20261204T120738751717Z_memory.md](sources/20261204T120738751717Z_memory.md) | `73202ed7fc44822d6aade5c91542291487e0a8ceb5869baa85d19b44c54175fc` |
| [20261204T122632282441Z_memory.json](sources/20261204T122632282441Z_memory.json) | `bbdb9184604bb1e1a53703ee8174f794e075027a4d2acfdec0b6e17f91410d39` |
| [20261204T122632282441Z_memory.md](sources/20261204T122632282441Z_memory.md) | `22a748f1aee2e2b306d7e1633a1a0a415b48c298f459b1bfe3d3492173f327da` |
| [20261204T122630685563Z_tasks.json](sources/20261204T122630685563Z_tasks.json) | `6a55d98fdf385d5824c9d690a7c15d84d7edf60d77c4a447bcf32299e0926c45` |
| [20261204T122630685563Z_tasks.md](sources/20261204T122630685563Z_tasks.md) | `50156fa8dd9d28e251be0919111ca656711925bee88f832ec75ee2bf721f7298` |
| [20261204T123217479641Z_staged_memory.json](20261204T123217479641Z_staged_memory.json) | `16fab027fc4457550e16df4f9f3a9f892b458b6ed43d36a38f37d9cae2f8143b` |
| [20261204T123217479641Z_staged_memory.md](20261204T123217479641Z_staged_memory.md) | `a0db55cf5344a8fa86e25cde1186a9a560832654beb6c13f2b786fa3f8cd4d15` |

## Verification

All six source files and both merger outputs matched their archived copies byte-for-byte. The four held-out file hashes also matched the owner's independent values. All 20 report/cache/backup directory fingerprints matched before and after inspection. The final dev cache and state tree contained 39 files, SHA-256 `d0c212bb089ec84bcd87020068ef619741f88fad5206dacdc9923c9c4624414f`. The final held-out tree contained 203 files, SHA-256 `0ba048a0fc1d2d41e7028e1becec82e31a17f2691fb291ad02b807350e58498d`. Each tree digest covers ordered relative paths, a NUL separator and binary SHA-256 file digests.

The existing replay-mode merger passed with credentials cleared and no dotenv file in a separate checkout at the execution pin. Credential-free `make lint` passed. `make test` passed 518 backend and 50 frontend tests. The review used zero live API requests.
