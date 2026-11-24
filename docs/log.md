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
- Next — Owner runs the live fixture-mode demo and reviews T04 before approving further work.
