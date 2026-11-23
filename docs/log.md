# Work log

- Done — Finalized T00 spike results and dashboard quotas. Selected `gemini-3.5-flash-lite` as the main LLM, `openai/gpt-oss-120b` as the second LLM, and local `all-MiniLM-L6-v2` for embeddings. [Spike results](spikes.md) [Call budget](budget.md)
- Blocked — None for T00 documentation. Forced termination was not independently confirmed in s4, and the live quota probe was skipped.
- Next — Wait for approval before starting T01.

- Done — Added the T01 backend foundation, including environment settings, Postgres startup table creation, and the health endpoint.
- Blocked — The live structured request and cache-hit check requires human execution. [T01 verification](t01-verification.md)
- Next — Finish reviewing T01 acceptance before starting T02.
