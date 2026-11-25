# Work log

- Done — Finalized T00 spike results and dashboard quotas. Selected `gemini-3.5-flash-lite` as the main LLM, `openai/gpt-oss-120b` as the second LLM, and local `all-MiniLM-L6-v2` for embeddings. [Spike results](spikes.md) [Call budget](budget.md)
- Blocked — None for T00 documentation. Forced termination was not independently confirmed in s4, and the live quota probe was skipped.
- Next — Wait for approval before starting T01.

- Done — Added the T01 backend foundation, including environment settings, Postgres startup table creation, and the health endpoint.
- Blocked — The live structured request and cache-hit check requires human execution. [T01 verification](t01-verification.md)
- Next — Finish reviewing T01 acceptance before starting T02.

- Done — Implemented the six T02 tools, shared Tavily calls, fictional fixtures, the executor approval gate, and redacted in-memory traces.
- Blocked — The live Tavily search and public page fetch require human execution. [T02 verification](t02-verification.md)
- Next — Review T02 acceptance before starting T03.

- Done — Implemented T03 supervisor planning, deterministic plan validation and ordering, and the planning CLI.
- Verified — The owner accepted four structurally valid live plans and the 172-test T03 suite. Minor semantic planning weaknesses are deferred to evaluation. [T03 verification](t03-verification.md)
- Next — T03 accepted for use in T04.

- Done — Added checkpointed graph execution, bounded parallel specialists, durable task lifecycle endpoints and the run CLI. Verified offline execution and cross-process PostgreSQL checkpoint reads. [T04 verification](t04-verification.md)
- Temporary deviations — Until T06, a low-confidence plan fails with `approval_required`. Gated email remains unexecuted and is recorded separately from an unattempted declaration. A verified report can be delivered with a warning. Blocked dependencies fail the task with any verified partial report.
- Accepted — Owner-run live fixture task `9682dee4-3696-45c5-828b-ecddbdaa6d18` produced `workspace/9682dee4-3696-45c5-828b-ecddbdaa6d18/report.md` at plan confidence 0.95. Subtasks s1–s3 finished and s4 was skipped. Annual totals were Boreal $810, Harbor $960 and Summit $1,260. Usage was 8,116 input tokens, 1,543 output tokens, $0.0062923 notional cost and approximately 73.172 seconds, excluding one cached response from live usage. Email was declared and never attempted. Offline and real PostgreSQL tests exercised the gate. Source URLs were missing and the “maximum security” claim lacked support. The possible PowerShell encoding issue remains unconfirmed. No Docker image build output was supplied.

- T05 milestone — Added the tool-free Reviewer rubric and deterministic verdict. Reviewer tests passed (17). Next: checkpointed retries, review transitions, report publication and integration verification.
- T05 milestone — Integrated per-attempt work and review records, independent budgets, reviewed report publication and fixture fault configuration. All 55 focused tests passed and strict mypy passed on 47 files. Remaining: deadline and independent-branch regressions, manual recovery evidence guide and full verification.

- Done — Completed T05 review, bounded recovery, verified publication and offline regressions. Final make lint passed (87 formatted files, 47 files checked by strict mypy). Final make test passed all 233 tests in 18.75 seconds.
- Manual — The owner-run live fixture demo must demonstrate the injected web_search error, subsequent accepted source evidence and a matching published report for the same task. [Verification commands](t05-verification.md)
- Next — Await T05 acceptance. The T04 confidence and sensitive-action rules remain in effect until T06.

- Live finding — T05 task `e002d41c-03a0-4e1b-806c-bd606f26f11b` was marked completed despite missing inputs and a report without the requested comparison or recommendation. The Supervisor assumed a local file, both reads failed, and the Analyst made zero calculator calls. Nonempty failure disclosures entered review as successful work. The Reviewer accepted the first and third subtasks at 0.75 despite incomplete outputs and incorrectly credited disclosure as complete for the second. Synthesis selected the verified report after the email-only skip. No search ran, so the injected fault was unobserved. The email call returned `invalid_input` before the gate and was incorrectly reported as unattempted.
- Correction — Commit `24b7ead` clarifies source selection, routes typed blocked results through the existing failure budget, scopes reviews and the email exception to the assigned work, and distinguishes unattempted, invalid and gated email calls. The owner approved the §5.5 amendment requiring both grounded and complete criteria to pass at the configured threshold. This prevents an accurate account of missing work from passing as the requested deliverable on score alone.
- Verified and pending — `make lint` passed Ruff and formatting on 87 files and strict mypy on 47 files. `make test` passed all 243 tests in 22.53 seconds. A fresh process reloaded three isolated PostgreSQL 16.14 checkpoints with FakeLLM. The blocked draft had no published report, the accepted report matched its receipt, and the 0.75 rejection persisted before the accepted revision was published. T05 acceptance awaits an owner-run canonical demo with a fresh cache, observed `web_search` fault and accepted recovery evidence. [Verification commands](t05-verification.md)

- Live finding — Task `706b209c-e6d2-4e55-bb23-56043394b405` completed intake. Its planner checkpoint recorded provider attempt-limit exhaustion after four retryable HTTP errors. The original statuses are unavailable. Both HTTP 429 and 5xx fit the evidence. The task recorded zero observed tokens and no report.
- Correction — `f947f4c` preserves the exhaustion reason, attempt count and last available HTTP status in safe diagnostics. Terminal task persistence precedes independent log and trace writes. `0b205d4` makes the fault checker exit cleanly for failed tasks and missing reports.
- Verified and pending — `make lint` passed Ruff, formatting on 87 files and strict mypy on 47 source files. `make test` passed all 250 offline tests in 17.07 seconds. T05 acceptance awaits the owner's fresh-cache live fixture run with observed fault and recovery evidence. [Verification commands](t05-verification.md)

- Live finding — Task `d44b7426-e652-445a-91b5-49199fec222c` failed with `subtask_blocked`. The first Researcher search matched the fixture and consumed the single retryable injected error. The second specialist attempt received that observation and the retry hint, then returned Blocked without making a lookup.
- Correction — `f2bc7fa` introduced Researcher prompt v2 with bounded guidance for repeating a necessary safe lookup across attempts. Its content participates in the existing cache key, and tool traces and reports identify the new version.
- Verified and pending — `make lint` passed Ruff, formatting on 88 files and strict mypy on 47 source files. `make test` passed all 252 offline tests in 14.25 seconds. Scripted rail-pass cases verified the actual retry request, recovery through accepted publication, and bounded persistent failure. Live model adherence and T05 acceptance await the owner's fresh-cache canonical run. [Manual verification commands](t05-verification.md)

- **T05 complete and accepted.** The owner verified live task `385a4cdc-60d4-4dc7-86f8-c1f23999a914` against the original T05 acceptance requirements. It completed with `error=null` and plan confidence 0.95. The CLI and fault checker both exited 0. With Researcher prompt v2, event 1 recorded the injected `web_search` error and event 2 supplied accepted recovery evidence. Both occurred within specialist attempt 1. Recovery required no additional automatic retry mechanism.
- **Execution and publication.** The Researcher, Analyst, and Writer subtasks finished. The email subtask was skipped with the warning `s4: Email was not sent; approval is required.` The published report had SHA-256 `c4bee113de622178093ac3527e4f768ba222b26befcb2ccea3f51723ded37f61`. The run used 22,223 input and 2,580 output tokens (24,803 total), with a recorded cost of $0.0131169 and a duration of 138.250 seconds.
- **Report quality.** The report gave annual costs of $810 for Boreal, $960 for Harbor, and $1,260 for Summit. It recommended Boreal for basic requirements and Harbor for additional storage and support. The published report lacks explicit source URLs. This remains an outstanding report-quality limitation outside the fault-recovery acceptance criterion.

- T06 milestone 1 — Added the approval repository, atomic conditional resolution, approval trace records, and API routes. The focused concurrent resolution test passed (1). Next are checkpoint transitions, recovery, and verification. Approval SSE delivery is deferred to T07 by owner decision.
- T06 milestone 2 — Added checkpointed approval intents, a separate interrupt node, exact sensitive-call continuations and bounded human recovery/override transitions. Two focused repository and graph tests passed. Next are task-service reconciliation, outbox publication, and integration coverage.
