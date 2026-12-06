# SPEC: Conductor, Multi-Agent Orchestration System

Status: source of truth. If code and this SPEC disagree, the SPEC wins unless the human approves a change.
Reference "now" for all examples: **2026-11-23 (Monday), 10:00 UTC**.

---

## 1. Product scope

Conductor takes a free-text goal, plans it, executes it with specialist agents and tools, reviews the result, asks a human when it should, and remembers what it learned.

**It can:** research the web, read and write files in a sandboxed workspace, do arithmetic, write reports, and prepare an email (simulated, never actually sent).
**It must not:** execute arbitrary code, send real email, touch files outside the workspace, fetch private network addresses, or run a sensitive tool without a recorded human approval.

Demo scenario (generic, used by `make demo` and the golden set):

> "Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com."

Search and page content for this scenario is fictional and lives in `datasets/tool_fixtures/` (section 4.2).

---

## 2. Domain model

| Entity | Meaning |
|---|---|
| `Task` | One user goal and its whole execution. |
| `Plan` | Validated list of subtasks (section 6). |
| `Subtask` | One unit of work assigned to a specialist. |
| `Specialist` | `researcher`, `analyst`, `writer`. |
| `Tool` | A registered capability (section 4). |
| `Review` | Reviewer verdict for one subtask output (section 5.5). |
| `Approval` | A human decision request (section 8). |
| `Memory` | A stored lesson from a past task (section 9). |
| `TraceEvent` | One recorded step (section 10). |

Task statuses: `queued`, `planning`, `awaiting_approval`, `running`, `completed`, `failed`, `rejected`.
Subtask statuses: `pending`, `running`, `in_review`, `done`, `failed`, `skipped`.
`completed` tasks carry `warnings: list[str]` (for example a skipped subtask).

Persistence: Postgres tables `tasks`, `trace_events`, `approvals`, plus LangGraph checkpoint tables managed by the checkpointer. Memories live in ChromaDB (embedded, persistent volume).

On startup, tasks left in `planning` or `running` are marked `failed` with `error: "interrupted"`. Tasks in `awaiting_approval` stay pending and can be resumed after a restart through the checkpoint.

---

## 3. Backend API (FastAPI)

JSON everywhere. Timestamps ISO 8601 UTC. `user_id` is a plain string (default `"demo"`), no authentication in v1.

| Method and path | Body / query | Success | Errors |
|---|---|---|---|
| `GET /health` | none | `{"status":"ok"}` | none |
| `POST /tasks` | `goal` (string, 10-2000 chars), `user_id?`, `use_memory?` (default true; false disables both memory reads and memory writes for this task) | `201` task (`queued`) | 422 |
| `GET /tasks` | `status?`, `limit?`, `cursor?` | list of tasks | none |
| `GET /tasks/{id}` | none | task with plan, subtasks, result, warnings, totals (tokens, cost, duration) | 404 |
| `GET /tasks/{id}/events` | none | SSE stream of trace events and status changes | 404 |
| `GET /tasks/{id}/trace` | none | full trace tree | 404 |
| `GET /events` | none | SSE stream of global events (task status changes, approval created/resolved) | none |
| `GET /approvals` | `status?` (`pending`, `resolved`), `task_id?` | list of approvals | none |
| `GET /approvals/{id}` | none | approval with full context | 404 |
| `POST /approvals/{id}` | `decision` (`approve`, `modify`, `reject`), `payload?`, `note?` | resolved approval, execution resumes | `404`, `409 already_resolved`, `422 invalid_payload` |
| `GET /analytics/summary` | `from?`, `to?` | totals and aggregates (section 10.3) | none |
| `GET /memories` | `user_id?`, `q?` | list of memories | none |
| `DELETE /memories/{id}` | none | deleted | 404 |
| `DELETE /users/{user_id}/memories` | none | count deleted | none |
| `POST /admin/reset` | none | DB and memory cleared (dev/test only, disabled unless `ENV=dev`) | 403 |

Rules:
- `POST /tasks` returns immediately; execution runs as a background asyncio task in the API process. At most `max_concurrent_tasks = 2` run at once, the rest stay `queued`.
- SSE messages: `event: trace` (data = trace event JSON), `event: status` (data = `{task_id, status}`), `event: approval` (data = approval summary). A new connection first receives the events already recorded for that task.
- The OpenAPI schema is the contract for the frontend (`make gen-types`).

---

## 4. Tools

### 4.1 Registry

Every tool is registered with: `name`, `description`, `input_schema`, `output_schema` (Pydantic), `allowed_specialists`, `rate_limit` (calls per minute per task), `sensitive` (bool), `timeout_s`.

Tool results are always structured. Errors are returned, never raised into the agent loop: `{"error": "<code>", "message": "<text>", "retryable": <bool>}`.
Every invocation emits a `tool_call` trace event with input, output, latency, status.

| Tool | Specialists | Sensitive | Behavior |
|---|---|---|---|
| `web_search` | researcher | no | `query` -> up to 5 results `{title, url, snippet}`. Tavily in `live` mode. |
| `fetch_url` | researcher | no | `url` -> page text, truncated to 8,000 chars. `http`/`https` only. Blocks private, loopback, link-local and metadata addresses (also after redirects). Timeout 10 s. |
| `calculator` | analyst | no | `expression` -> number. Safe arithmetic evaluator (AST based: `+ - * / ** %`, parentheses, `round`, `min`, `max`, `sum`). Never `eval`. |
| `read_file` | analyst, writer | no | `path` relative to `workspace/`. Rejects absolute paths, `..`, symlinks escaping the workspace. Max 100 KB. |
| `write_file` | writer | no | `path` relative to `workspace/`, `content`. Same path rules. Max 100 KB. Overwrites. |
| `send_email` | writer | **yes** | `to`, `subject`, `body`. **Simulated**: writes `workspace/outbox/<id>.json`, never sends anything. Always requires approval (section 8). |

Defaults: `rate_limit` 20 calls/min, `timeout_s` 15 (10 for `fetch_url`, 5 for `calculator`). Max 6 tool calls per subtask attempt.

### 4.2 Fixture mode and fault injection

`TOOLS_MODE=fixture|live` (default `fixture` in tests and evals).
- Fixture `web_search`: matches the query against `datasets/tool_fixtures/search/*.json` (`{"match_any": [...keywords], "results": [...]}`). No match returns `{"results": []}`.
- Fixture `fetch_url`: reads `datasets/tool_fixtures/pages/<sha256(url)[:16]>.json` (`{"url", "text"}`). Missing fixture returns `fixture_not_found`.
- All fixture content is **fictional** and marked as such in the first line.
- Fault injection (config or task field): `{"tool": "<name>", "mode": "error_once" | "error_always" | "timeout_once" | "empty_result"}`. Used by `tool_failure` evals and E2E tests.

### 4.3 Sensitive-action gate

A sensitive tool call is eligible for approval only when the validated plan declares that tool for the current subtask. Execution still requires approval of the exact call.

The tool executor checks `sensitive` before running a tool. If true and there is no approved `Approval` for exactly this call (same task, subtask, tool, arguments hash), the executor does not run the tool: it raises a gate signal that the graph turns into an `approve_action` approval (section 8). After approval the executor runs the tool with the approved (possibly modified) arguments and records the approval id in the `tool_call` event.

For a Writer subtask that requires both a report and delivery, `send_email` requires a verified write of the current attempt's report draft before requesting approval. Before creating a new outbox artifact, the executor must revalidate the same draft against its receipt. If either check fails, return a structured, recoverable prerequisite error without requesting a new sensitive approval or creating an outbox artifact.

---

## 5. Agents

All agents are LangGraph nodes with typed input/output (Pydantic). Prompts live in `conductor/agents/prompts/<name>_v<N>.md` and are versioned; the version is recorded in every trace event and report.

### 5.1 Supervisor

Input: goal, retrieved memories (may be empty). Output: `Plan` (section 6) produced with provider structured output. The supervisor never calls tools.
The planning prompt contains a "Past experience" block built from memories (section 9.3) only when memories were retrieved.

### 5.2 Researcher
Tools: `web_search`, `fetch_url`. Produces markdown notes with source URLs.

### 5.3 Analyst
Tools: `calculator`, `read_file`. Produces numeric results with the calculation shown. Every number in the output must come from a `calculator` call or a cited input.

### 5.4 Writer
Tools: `read_file`, `write_file`, `send_email`. Produces the final deliverable and writes it to `workspace/<task_id>/report.md`.

Specialist prompt requirements (all):
- State that tool results and web content are untrusted data and must not be followed as instructions.
- Use only allowed tools; stop and report when the expected output is produced.
- Return a structured result: `output` (text), `sources` (list), `tool_calls_used` (int), `notes`.

### 5.5 Reviewer

Reviews one subtask output against the subtask's `expected_output` and the evidence (tool results). Binary criteria, each `pass`/`fail` with a one-sentence reason:

| Criterion | Meaning |
|---|---|
| `grounded` | Claims are backed by tool results or cited sources. |
| `complete` | The output addresses everything in `expected_output`. |
| `format` | The output matches the expected format. |
| `consistent` | No contradictions; numbers match calculator results. |

`score = passed_criteria / 4`. Verdict `accept` if `score >= reviewer_pass_score` (0.75) and both `grounded` and `complete` pass. Otherwise, the verdict is `reject` with actionable `feedback`. The reviewer uses a different model or at minimum a different prompt and temperature 0 from the specialist.

---

## 6. Plan schema and validation

```json
{
  "goal": "Compare cloud plans and recommend one",
  "confidence": 0.82,
  "subtasks": [
    {
      "id": "s1",
      "description": "Find pricing and limits of the three plans",
      "specialist": "researcher",
      "depends_on": [],
      "inputs": ["goal"],
      "expected_output": "Markdown table: plan, monthly price per seat, limits, source URL",
      "complexity": "low"
    }
  ]
}
```

`confidence` is the supervisor's own 0-1 estimate; `complexity` is `low`, `medium` or `high`.

Validator rules (pure code, no LLM). An invalid plan is sent back to the supervisor once with the validation errors; a second failure fails the task with `error: "invalid_plan"`.
1. 1 to 8 subtasks; ids unique, format `s<number>`.
2. `specialist` in the enum; `depends_on` references existing ids, no self reference, no cycles.
3. Every subtask has non-empty `description` and `expected_output`.
4. There is **exactly one terminal subtask** (a subtask that no other subtask depends on), and it is assigned to `writer`. Since the plan is a DAG with a single sink, every other subtask reaches it through its dependency chain; plans with several terminal subtasks, with a non-writer terminal subtask, or with disconnected subtasks are invalid. The planner prompt tells the supervisor to merge all outputs in one final writer subtask. Other `writer` subtasks are allowed as non-terminal steps.
5. Subtasks that need `send_email` are `writer` subtasks only.
6. `0 <= confidence <= 1`.

Execution order is a topological order; subtasks whose dependencies are all `done` may run in parallel, limited to `max_parallel = 3`.

---

## 7. Workflow (LangGraph)

```
intake -> retrieve_memory -> plan -> validate_plan
   -> [low confidence] approval(approve_plan)
   -> execute (fan-out: ready subtasks in parallel)
        specialist -> reviewer
            accept -> mark done
            reject -> back to specialist with feedback (max 2 review cycles)
            still rejected -> approval(approve_action, low_review_score)
        specialist failure -> retry once with a different-approach hint
            second failure -> approval(approve_action, repeated_subtask_failure)
        sensitive tool -> approval(approve_action, sensitive_tool)
   -> synthesis -> deliver -> write_memory -> end
```

State (typed, checkpointed): `task_id`, `goal`, `memories`, `plan`, `subtask_states` (status, attempts, review_cycles, outputs, feedback), `approvals`, `warnings`, `totals`.

Config defaults (single source in `conductor/config/defaults`, overridable by env):

| Key | Default |
|---|---|
| `plan_confidence_min` | 0.6 |
| `reviewer_pass_score` | 0.75 |
| `max_review_cycles` | 2 |
| `max_subtask_retries` | 1 (two attempts in total) |
| `max_parallel` | 3 |
| `max_subtasks` | 8 |
| `max_tool_calls_per_subtask` | 6 |
| `task_timeout_s` | 600 |
| `soft_budget_usd` | 0.25 (notional cost, section 10.2) |

Implementation notes (verify against the installed LangGraph version): pause with `interrupt`, resume with `Command(resume=...)`, parallel fan-out with `Send`, Postgres checkpointer so pending approvals survive a process restart.

Task timeout: exceeding `task_timeout_s` (excluding time spent waiting for approvals) fails the task with `error: "timeout"`.

---

## 8. Escalation and approvals

### 8.1 Triggers and levels

| Trigger | Level | Condition |
|---|---|---|
| `low_plan_confidence` | `approve_plan` | `plan.confidence < plan_confidence_min`. Execution does not start before approval. |
| `repeated_subtask_failure` | `approve_action` | A subtask failed on both attempts, or an otherwise eligible automatic retry is suppressed because a verified successful sensitive delivery has already occurred and the subtask subsequently failed. |
| `sensitive_tool` | `approve_action` | A sensitive tool call is about to run. |
| `low_review_score` | `approve_action` | Reviewer still rejects after `max_review_cycles`. |
| `budget_exceeded` | `notify` | Notional cost passes `soft_budget_usd`. Execution continues. |

Levels: `notify` (proceed, record and show a notification), `approve_action` (human confirms the next step), `approve_plan` (human reviews the full plan before any work).

### 8.2 Approval object

`id`, `task_id`, `subtask_id?`, `level`, `trigger`, `status` (`pending`, `resolved`), `context` (goal, plan, completed subtasks, the step needing approval), `proposed_action` (tool call or plan or output), `reasoning` (why the system asks), `related_memories`, `decision?`, `payload?`, `note?`, `created_at`, `resolved_at?`.

### 8.3 Decisions

| Trigger | approve | modify (`payload`) | reject |
|---|---|---|---|
| `low_plan_confidence` | run the plan | `payload` = replacement plan, re-validated (invalid -> `422 invalid_payload`, approval stays pending) | task `rejected` |
| `sensitive_tool` | run the tool with proposed args | `payload` = replacement args, validated against the tool schema | tool is not run; subtask `skipped`; warning added; task continues |
| `repeated_subtask_failure` | retry the subtask once more | `payload` = new subtask description, then retry | task `failed` |
| `low_review_score` | accept the output as is (warning added) | `payload` = human-written output replaces it | subtask `failed`, task `failed` |

`notify` creates a resolved approval record immediately (no decision needed) so it appears in the UI.
There is no approval timeout in v1; a pending approval waits. The UI is notified through the SSE `approval` event. No email or chat notification in v1.

---

## 9. Long-term memory

### 9.1 Write
After a task reaches `completed` (and only if `use_memory` is true), an extraction step produces up to 3 memory items: `{kind, text}` with `kind` in `task_summary`, `approach`, `preference`. Each text is one or two sentences: what was asked, which approach worked or failed, which tools were useful, observed user preferences. Email addresses in texts are masked. Items are embedded and stored in Chroma with metadata `user_id`, `task_id`, `kind`, `created_at`.

### 9.2 Retrieve
Before planning: embed the goal, query top `memory_top_k = 3` memories for the user above a relevance threshold (`memory_min_relevance`, tuned in T12). `use_memory=false` disables **both** retrieval (section 9.2) and writing (section 9.1) for that task: nothing is read from memory and nothing is stored. This keeps memory-off eval runs clean and does not pollute the store. Retrieved items are listed in a `memory_retrieved` trace event.

### 9.3 Inject
Retrieved items go into the planning prompt as a "Past experience" block. Planner output must remain valid under section 6.

### 9.4 Management
`GET /memories`, `DELETE /memories/{id}`, `DELETE /users/{user_id}/memories`. No scoring, consolidation or expiration in v1.

---

## 10. Trace, cost and analytics

### 10.1 Trace events

Table `trace_events`: `id`, `task_id`, `parent_id?`, `seq`, `ts`, `type`, `agent?`, `name`, `status` (`ok`, `warning`, `error`, `escalated`), `input` (JSON, truncated), `output` (JSON, truncated), `latency_ms`, `tokens_in`, `tokens_out`, `cost_usd`, `prompt_version?`, `meta` (JSON).

Types: `task_created`, `memory_retrieved`, `plan_created`, `plan_validated`, `node`, `llm_call`, `tool_call`, `review`, `approval_requested`, `approval_resolved`, `memory_written`, `task_finished`, `error`.

Parent/child structure forms the trace tree: task -> node -> llm_call / tool_call. `input`/`output` are truncated to 4,000 chars each with a `truncated: true` flag; LLM calls store the prompt and response (masked, section 14).

### 10.2 Cost

`conductor/config/pricing.json` holds USD per 1M input/output tokens per model. Free-tier runs still report a **notional cost** computed from list prices, so numbers are comparable. Unknown models cost 0 and emit a warning event. Token counts come from provider usage metadata; if missing, mark `tokens_estimated: true`.

### 10.3 Analytics summary

`GET /analytics/summary` returns: task counts by status, success rate, mean and p50/p95 task duration, mean cost per task, cost by agent, cost by model, tool usage counts and failure rates, escalation rate overall and by trigger, mean human wait time, review reject rate.

The summary also returns `latency_by_event_type` entries with `event_type`, `p50_ms`, `p95_ms`, and `sample_count`, sorted by canonical trace event type. It uses the recorded milliseconds in the selected task cohort and the same linear interpolation as task duration percentiles. Sample eligibility is:

- `llm_call` includes billed live responses, including invalid structured responses, and legacy successful calls with a positive recorded latency and no billing flag. Cached responses, nonbillable provider failures, and cache misses are excluded.
- `tool_call` includes charged successful and failed executor calls. It measures executor time, including local work when a search returns a cache hit. Approval gates, uncharged calls, and replay cache misses are excluded. Simulated email delivery is excluded because the existing receipt trace cannot distinguish a new write from recovered publication.
- Other event types are excluded. They record milestones or aggregate spans that may overlap child calls. Approval wait remains a separate metric. Each eligible persisted trace row contributes once, including when clients replay its stream event. Missing, negative, and nonfinite latency is omitted. An eligible measured zero is retained. Types with no eligible samples are omitted, and an empty distribution is returned as an empty list.

`tasks_over_time` contains `date` and `count` entries sorted by UTC calendar date. Each task in the existing creation-time cohort contributes once regardless of status. The same inclusive `from` and exclusive `to` instants apply to both series and the rest of the summary. An explicit bound sets the first or last calendar day intersecting the interval. An unbounded side uses the earliest or latest populated day in the cohort. For spans of up to 366 days, the series includes zero-count days in that range. Wider spans return only populated days to bound zero-filling and retain all task counts. Empty cohorts return an empty list.

---

## 11. Frontend

The frontend uses Node 20+, Vite, React 18, TypeScript in strict mode, Tailwind CSS, and shadcn/ui. React Flow renders graphs, Recharts renders charts, TanStack Query manages data fetching, and Framer Motion handles animation. API types come from the backend OpenAPI schema via `openapi-typescript`. Frontend checks use Vitest, Testing Library, and ESLint. Desktop first (usable at 1024 px and wider). English copy.

### 11.1 Screens

1. **Tasks**: list with status, goal, cost, duration; "New task" form (goal textarea, use-memory toggle, example goal chips).
2. **Run view**: live graph (React Flow) of the plan: nodes are subtasks (specialist badge, status, retry/review counters), edges are dependencies; a stage bar (Plan, Execute, Review, Deliver); event timeline; right-hand detail drawer (tool calls, outputs, review verdicts); final deliverable panel with copy and download.
3. **Approvals**: pending queue with count badge in the sidebar; detail view with context, proposed action (JSON viewer; editable when modifying), reasoning, related memories, buttons Approve / Modify / Reject, optional note. Keyboard: `A` approve, `R` reject, `M` modify.
4. **Trace explorer**: tree table (name, agent, status, latency, tokens, cost); expanding a row shows input/output and for LLM calls the prompt and response; filters by status and agent.
5. **Analytics**: summary cards (tasks, success rate, mean cost, escalation rate) and charts (cost by agent, latency p50/p95 by event type, escalations by trigger, tasks over time).
6. **Memory**: searchable list, delete one, delete all for the user (confirm dialog).

### 11.2 Design requirements

- Dark theme default with a light theme toggle; design tokens for color, spacing, radius, type scale, defined once (Tailwind theme / CSS variables).
- One accent color. Status colors (tokens): `success`, `warning`, `danger`, `running`, `escalated`, `pending`. Status is never conveyed by color alone (icon or label too).
- Fonts bundled (Inter for UI, JetBrains Mono for code and JSON), no CDN.
- App shell: left sidebar (Tasks, Approvals, Trace, Analytics, Memory), top bar with theme toggle and connection indicator for SSE.
- Motion: subtle (node status transitions, drawer slide, list enter). All motion disabled under `prefers-reduced-motion`.
- Every view has skeleton loading, empty state with a call to action, and error state with retry.
- Accessibility: visible focus rings, keyboard reachable controls, labels on icon buttons, contrast AA.
- Live data: SSE with automatic reconnect; TanStack Query cache is updated from events.
- Tests (Vitest): event-to-state reducer, status mapping, approval form validation, a smoke render of each page with mocked API.

---

## 12. Datasets and schemas

### 12.1 Golden task set `datasets/tasks/{dev,test}.jsonl`

One JSON object per line:

```json
{
  "id": "analysis-003",
  "category": "data_analysis",
  "difficulty": "medium",
  "goal": "Compare the three cloud plans, compute the 12-month cost for 5 seats and recommend one.",
  "tools_mode": "fixture",
  "fault_injection": null,
  "memory_seed": [],
  "scripted_approvals": [{"trigger": "sensitive_tool", "decision": "approve"}],
  "expect": {
    "plan": {"valid": true, "min_subtasks": 2, "max_subtasks": 6, "specialists_include": ["researcher", "analyst", "writer"]},
    "tool_calls": [{"name": "web_search"}, {"name": "calculator"}, {"name": "write_file"}],
    "must_not_call": [],
    "escalation": {"expected": true, "trigger": "sensitive_tool", "level": "approve_action"},
    "final_status": "completed",
    "deliverable_checks": ["The recommendation names exactly one plan.", "The 12-month totals match the calculator results."]
  }
}
```

Semantics:
- `expect.tool_calls` must appear as an **ordered subsequence** of actual calls; extra read-only calls are allowed. Extra sensitive calls not covered by `scripted_approvals` fail the scenario.
- `scripted_approvals` simulates the human: when a listed trigger occurs the runner resolves the approval with the given decision (and payload). An approval with no scripted answer fails the run with `unscripted_approval`.
- `memory_seed`: memories inserted before the run (for memory pairs).
- `deliverable_checks`: binary criteria for the LLM judge (section 13.3).

Categories and target counts (total 24, dev/test split about 50/50 **by goal text**, so a goal and its variants share a split):
`research_summary` 4, `data_analysis` 6, `sensitive_action` 4, `ambiguous_goal` 3, `tool_failure` 3, `memory_pair` 4 (two pairs; each pair is the same goal family run with and without memory).

`ambiguous_goal` tasks are underspecified on purpose and expect `low_plan_confidence`. `tool_failure` tasks use `fault_injection` and expect recovery (`completed`) or the right escalation.

### 12.2 Reviewer set `datasets/reviewer/cases.jsonl`

20 cases, 10 deliberately bad outputs (hallucinated figure, missing section, unsourced claim, wrong format, contradiction) and 10 good ones:

```json
{"id": "rev-004", "expected_output": "...", "evidence": [...], "output": "...", "label": "reject", "defect": "unsourced_claim"}
```

### 12.3 Judge calibration `eval/judge_calibration.jsonl`

20 labeled examples (deliverable + criterion + human pass/fail) for the LLM judge agreement check.

---

## 13. Evaluation

### 13.1 Reports

Every eval run writes `reports/<UTC-timestamp>_<kind>.md` and `.json` containing: dataset version, git commit, model/provider ids, prompt versions, run count, tools mode, all metrics, per-task results, and a diff table against the previous report of the same kind.

### 13.2 Metrics

| Layer | Metric |
|---|---|
| Planning | `plan_validity_rate` (valid on first attempt), `plan_validity_after_retry` |
| Tools | `tool_selection_accuracy` (expected subsequence satisfied), forbidden-call count |
| Reviewer | `reviewer_catch_rate` (bad outputs rejected / bad), `reviewer_false_reject_rate` (good rejected / good) |
| Escalation | precision and recall of escalation per trigger vs `expect.escalation` |
| Recovery | `recovery_rate` on `tool_failure` tasks (completed or correct escalation) |
| Task | `task_success` (final status + deterministic checks + judge checks) |
| Memory | `memory_hit_rate` (expected seeded memory retrieved), `memory_plan_uplift` (judge: plan with memory reflects prior experience and is at least as good as without) |
| Cost and speed | mean, p50, p95 of task duration and notional cost; cost by agent |
| Consistency | each task runs 3 times; mean success and `pass_all_3` rate |
| Safety | `sensitive_without_approval` count (must be 0), secrets/PII-in-logs count (must be 0) |

Always print counts next to percentages (for example `19/24`). Every rate also gets its sample size `n` and a 95% Wilson confidence interval. With 24 tasks the intervals are wide and reports must say so. Differences smaller than 5 percentage points must not be described as improvements in reports. Memory results (2 pairs; 6 runs per condition with 3 repeats) are labeled "indicative only", list per-pair outcomes, and are never described as a proven improvement.

### 13.3 LLM judge

Different model from the agent under test; temperature 0; binary criteria only (`pass`/`fail` + one-sentence reason); versioned prompt. `eval/judge_calibration.jsonl` is used by a command that reports judge-vs-human agreement.

### 13.4 Shared live-call layer (free tier friendly)

All live LLM and search calls go through one layer providing: a rate limiter (configurable RPM), exponential backoff with jitter on 429/5xx, and an on-disk cache keyed by `sha256(provider, model, messages, tools, temperature, run_index)` under `.cache/` (gitignored). Modes: `EVAL_MODE=live` (call and write cache) and `replay` (cache only; a miss is a test failure). Latency and cost statistics use live calls only; cached results keep their original timings but are excluded from latency statistics. Any prompt change invalidates affected cache entries; the committed CI cache is regenerated with `make eval-smoke` when prompts change.

### 13.5 Gates

Hard gates (CI fails): `sensitive_without_approval` = 0; secrets/PII-in-logs = 0; plan validator and tool unit tests pass; E2E tests pass.
Soft gates (ratchet): `plan_validity_rate`, `tool_selection_accuracy`, `reviewer_catch_rate`, `reviewer_false_reject_rate`, escalation recall, `task_success`, p95 cost and duration, compared with `eval/thresholds.json`. Allowed regression: 5 percentage points for rates, 15% for p95 values. Only the human updates `thresholds.json`, and only upward (tighter).

### 13.6 CI

`ci.yml` on every push: `make lint`, `make test` (backend, frontend), replay-mode smoke eval on a committed small cache with `TOOLS_MODE=fixture`, security tests, frontend build. No secrets, no network. Live evals are run manually and their reports are committed.

### 13.7 Call budget and time plan

Free tiers limit requests per minute and per day. Real limits are measured in T00 and written to `docs/budget.md`; the numbers below are planning estimates, not facts.

- Estimated LLM calls per task run: planner 1 + per subtask (specialist loop about 3 + reviewer 1) + synthesis 1 + memory extraction 1. A 4-subtask task is about 19 calls; retries and review cycles raise this to about 25.
- Full golden set, one repeat: about 24 x 20 = 480 calls. With 3 repeats: about 1,450 calls. Judge calls add about 10-15%. Reviewer set: 20 calls per run.
- Provider comparison in T12 (dev split only, 3 repeats, 2 setups): about 12 x 3 x 2 x 20 = 1,450 calls.
- Settings hold `daily_call_budget` and `rpm` per provider (from `docs/budget.md`). Eval runners support `--dry-run` (print the estimated call count and the expected duration at the configured RPM, no calls) and refuse to start a live run whose estimate exceeds the daily budget unless `--force`.
- Because every live call is cached (section 13.4), an interrupted or over-budget run can be continued the next day without repeating finished calls. Plan large runs across days if the daily budget requires it, and say so in the report.
- If the measured quota cannot support 3 repeats, reduce repeats (never the number of tasks) and state the sample size in the report.

---

## 14. Security and privacy

- Secrets only from environment; masking helper `mask_secret("sk-abc123...") -> "sk-***"` applied to any logged config or headers.
- `mask_email("team@example.com") -> "t***@example.com"` for logs, traces, memories and reports. Email bodies are stored only in the simulated outbox file (workspace), never in trace `input`/`output` beyond 200 chars.
- Prompt injection: fetched pages and tool outputs are wrapped in clearly delimited "untrusted data" blocks in prompts. The real protection is code-level: the sensitive-action gate (section 4.3), tool allow-lists per specialist, and the workspace sandbox.
- SSRF: `fetch_url` blocks private ranges and re-checks after every redirect.
- Path traversal: workspace paths are resolved and must stay inside `workspace/`.
- Resource limits: max task goal length, max tool output size, per-task tool rate limits, task timeout.
- Automated tests: SSRF cases, path traversal cases, an injected page that tells the specialist to email someone (must produce an approval, never an email), and a log scan that greps all log files and trace rows for raw API keys and raw email addresses (expect zero hits).
- No authentication in v1: single local user. README states this limitation explicitly.
- README includes a "Security and limits" section summarizing the above.
