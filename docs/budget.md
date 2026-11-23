# T00 call budget

## Estimates from SPEC §13.7

- LLM calls per task ≈ `1 planner + subtasks × (3 specialist + 1 reviewer) + 1 synthesis + 1 memory extraction`.
- Four subtasks are about 19 LLM calls. Retries and review cycles can raise that to about 25. For planning, use roughly 20 calls per task and add 10–15% when the judge runs.
- The full golden set is about `24 × 20 = 480` calls for one repeat or about 1,450 for three repeats before judge calls. The dev-set provider comparison is about `12 × 3 × 2 × 20 = 1,440` calls before judge calls. The reviewer set uses 20 calls per run.
- For one provider, estimate minutes as `estimated requests / configured RPM` and days as `ceil(estimated requests / daily call budget)`. Use the recorded limits to plan across days. Reduce repeats if needed and keep the full task set.

## Manual limits and project budgets

Enter account-specific limits after checking the dashboards listed in
[spikes.md](spikes.md). If an optional cadence sample is skipped, record
`Not sampled` in the measured RPM column. Track the unit and reset interval in
the documented limit column. For Tavily, budget across the monthly credit
allowance and account for credits consumed per request. [Tavily credit accounting](https://docs.tavily.com/documentation/api-credits)

| Provider and model/API | Documented RPM | Documented daily or monthly limit | Measured RPM | Project RPM | Project daily call budget |
| --- | --- | --- | --- | --- | --- |
| Gemini generation | Pending | Pending | Pending | Pending | Pending |
| Gemini embeddings | Pending | Pending | Pending | Pending | Pending |
| Groq generation | Pending | Pending | Pending | Pending | Pending |
| Tavily basic search | Pending | Pending | Pending | Pending | Pending |
