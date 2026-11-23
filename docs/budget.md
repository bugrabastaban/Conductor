# T00 call budget

## Estimates from SPEC §13.7

- LLM calls per task ≈ `1 planner + subtasks × (3 specialist + 1 reviewer) + 1 synthesis + 1 memory extraction`.
- Four subtasks are about 19 LLM calls. Retries and review cycles can raise that to about 25. For planning, use roughly 20 calls per task and add 10–15% when the judge runs.
- The full golden set is about `24 × 20 = 480` calls for one repeat or about 1,450 for three repeats before judge calls. The dev-set provider comparison is about `12 × 3 × 2 × 20 = 1,440` calls before judge calls. The reviewer set uses 20 calls per run.
- For one provider, estimate minutes as `estimated requests / configured RPM` and days as `ceil(estimated requests / daily call budget)`. Use the recorded limits to plan across days. Reduce repeats if needed and keep the full task set.

## Dashboard limits and project planning ceilings

T00 used user-observed dashboard limits. The live quota probe was skipped, so
measured RPM is unavailable. For the two selected LLMs, the reported request
limits serve as planning ceilings. Token limits can constrain actual throughput
before the RPM ceiling. [Dashboard sources and spike results](spikes.md#s7-quotas)

| Provider and model/API | Dashboard RPM | Dashboard RPD | Dashboard TPM | Dashboard credits | Measured RPM | Project RPM ceiling | Project daily call ceiling |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Gemini `gemini-3.5-flash-lite` | 15 | 500 | 30,000 | — | Not sampled | 15 | 500 |
| Groq `openai/gpt-oss-120b` | 30 | 1,000 | 8,000 | — | Not sampled | 30 | 1,000 |
| Tavily Researcher Free, basic search | Unreported | Unreported | — | 100 credits, reset period unreported | Not sampled | Unset | Unset |

Groq's published Free Plan row for `openai/gpt-oss-120b` matches the three
dashboard values above. [Groq rate limits](https://console.groq.com/docs/rate-limits)

The selected embedding model, `all-MiniLM-L6-v2`, runs locally and uses no
provider request quota. Gemini embeddings were used for the s6 comparison.
