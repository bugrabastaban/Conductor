# Provider quotas and evaluation budget

## Estimates from SPEC §13.7

- LLM calls per task ≈ `1 planner + subtasks × (3 specialist + 1 reviewer) + 1 synthesis + 1 memory extraction`.
- Four subtasks are about 19 LLM calls. Retries and review cycles can raise that to about 25. For planning, use roughly 20 calls per task and add 10–15% when the judge runs.
- The full golden set is about `24 × 20 = 480` calls for one repeat or about 1,450 for three repeats before judge calls. The dev-set provider comparison is about `12 × 3 × 2 × 20 = 1,440` calls before judge calls. The reviewer set uses 20 calls per run.
- For one provider, estimate minutes as `estimated requests / configured RPM` and days as `ceil(estimated requests / daily call budget)`. Use the recorded limits to plan across days. Reduce repeats if needed and keep the full task set.

## Account limits and enforcement

On November 29, 2026 the owner checked these ceilings in the two project accounts' free-tier dashboards. Remaining quota, reset times and sustained throughput were not measured. The Gemini TPM figure supersedes the initial dashboard observation of 30,000 TPM, which also showed 15 RPM and 500 RPD. The initial Groq dashboard showed 30 RPM, 1,000 RPD and 8,000 TPM. These are historical account observations. Current limits and remaining allowance are available in the provider dashboards. [Gemini rate limits](https://aistudio.google.com/rate-limit) · [Groq account limits](https://console.groq.com/settings/limits)

| Provider and role | RPM | RPD | TPM | TPD |
|---|---:|---:|---:|---:|
| Gemini `gemini-3.5-flash-lite`, primary agent and Reviewer | 15 | 500 | 250,000 | Unconfirmed |
| Groq `openai/gpt-oss-120b`, independent judge | 30 | 1,000 | 8,000 | 200,000 |

Tavily Researcher Free previously showed 100 credits, reset period unreported. Fixture search and local MiniLM embeddings consume zero provider requests in T11.

| Control | Implemented behavior |
|---|---|
| RPM | `Settings.provider_rpm` reads `GEMINI_RPM` and `GROQ_RPM` (15 and 30). `LiveCalls.call/_acquire` uses a rolling 60-second queue per provider per instance. Every upstream attempt, including a failed attempt or retry, consumes a slot. Cache hits and replay misses consume none. A burst within the window is possible. |
| Retries | The Gemini SDK makes one attempt and the Groq adapter issues one HTTP POST per invocation. The shared layer retries HTTP 429 and 5xx with backoff, jitter and Retry-After, subject to four total attempts and a 120-second wait budget by default. A 429 does not identify which quota was reached. |
| Concurrency | Parallel workers and the independent judge inside one task runner use one `IndexedCalls` instance with separate provider queues. The API service shares its application instance. Separate invocations of calibration, smoke, Reviewer, backend and baseline have independent limiters. Run windows serially and allow the previous minute to clear between processes using the same provider. |
| RPD | `eval.common.preflight` compares the cold-cache estimate for each invocation with `GEMINI_DAILY_CALL_BUDGET` or `GROQ_DAILY_CALL_BUDGET` (500 and 1,000). Estimates include retry allowances. Actual attempts do not debit a cumulative daily counter. Preflight cannot see prior spend, other clients, later retries or remaining account quota. |
| TPM and TPD | Documentation only. No token-limit configuration, reservation or admission check exists. Concurrency and request pacing retain their existing settings. |

**Token evidence.** The Groq adapter reads prompt and completion counts when supplied. `IndexedCalls` records usage for calibration and per-criterion judgments. Use billable, uncached, complete, non-estimated counts. Missing counts can produce a byte-based estimate or an incomplete observation in `charge`. Failed requests can lack usage entirely. Reports cannot reconstruct the provider's rolling account ledger.

At 30 Groq requests in one minute, an average above about 267 total tokens per request can exceed 8,000 TPM. At 49 requests in window 1, about 4,082 tokens per request would consume an entire 200,000-token day. These are capacity calculations assuming otherwise unused quota. The T00 Groq spike used 366 tokens on a different request. There is no measured T11 judge token distribution from which to forecast consumption. Longer evidence-bearing judgments can exhaust TPM even at modest RPM.

**Proposed protection for unattended execution.** Add a persistent per-account count that admits each upstream attempt against the day's remaining project allowance. For the judge, reserve conservative input plus capped output tokens before dispatch and reconcile with returned usage. This requires separate implementation and verification. Until then use supervised windows, dashboard headroom and the stop procedure. [T11 verification](t11-verification.md)
