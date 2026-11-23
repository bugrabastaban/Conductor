# TASKS

Ordered work plan. One task at a time, in order. A task is about one focused working day; a few are heavier (T05, T06, T11 to T13) and may take longer. Days are not fixed to dates: do not start the next task before the acceptance criteria pass.

**Labels:** `[CODEX]` = coding agent does it. `[MANUAL]` = the human does it (the agent only prepares scripts and instructions). Manual steps are limited to getting API keys, hands-on testing, and recording the demo.

**Models:** each task has a `Model:` line saying which model to use. `Sol` = GPT 6.2 Sol (fast, for simple and well-specified coding). `Astra` = GPT 6.2 Astra (for complex, security-sensitive or design-heavy work). Numbers refer to the `[CODEX]` items of that task.

**Model rules:**
- Start each task with the model listed. If a task lists both, run the Astra items first, then the Sol items.
- If Sol fails the same item twice (tests still red, wrong approach), rerun that item with Astra instead of retrying a third time.
- Astra items: always ask for the short plan first and read it before the code is written. Sol items: the plan is optional for trivial items.
- Anything touching the sensitive-action gate, SSRF, path sandbox, checkpointing or approvals gets its diff read carefully whichever model wrote it.

## How to start any task (paste into Codex)

```
Read AGENTS.md and docs/SPEC.md. Then execute task <ID> from docs/TASKS.md.
Follow the working protocol in AGENTS.md. Do not start other tasks.
Stop and ask if SPEC is ambiguous.
```

## How the human reviews any task

1. Read the agent's final report (Done / Verified / Not verified / Deviations / Questions).
2. Run the acceptance commands yourself.
3. Skim the diff. Ask for fixes before moving on. Do not start the next task with failing tests.

---

## Model summary

| Task | Sol | Astra |
|---|---|---|
| T00 | 1, 2 (s1-s3, s6), 3 | 2 (s4, s5) |
| T01 | 1-5 | 6-8 |
| T02 | 2, 4, 6 | 1, 3, 5, 7 |
| T03 | 3-5 | 1, 2 |
| T04 | 4 | 1, 2, 3, 5 |
| T05 | none | all |
| T06 | none | all |
| T07 | 2, 4 | 1, 3, 5 |
| T08 | 1, 4, 5 | 2, 3 |
| T09 | 1, 3, 6, 7 | 2, 4, 5 |
| T10 | 1, 4, 5, 7 | 2, 3, 6 |
| T11 | 5 | 1-4 |
| T12 | 2, 3, 5 | 1, 4 |
| T13 | 3, 4 | 1, 2 |
| T14, T15 | all | none |
| T16 | none | all |

---

## Milestones

| Milestone | After task | Meaning |
|---|---|---|
| M1 | T08 | Backend complete: plan, execute, review, approve, trace, memory |
| M2 | T10 | Full UI: the demo runs from the browser |
| M3 | T12 | Eval complete, numbers in reports |
| M4 | T15 | Delivered |

---

## T00: Preparation and risk spikes

**Model:** Sol for items 1 and 2 (skeleton, spikes s1, s2, s3, s6) and item 3. Astra for spikes `s4` and `s5` (LangGraph interrupt/restart and parallel fan-out); their result decides the design of T04 to T06.

**Goal:** find out early what does not work. Choose the providers.

**[MANUAL]**
1. Create Gemini (Google AI Studio), Groq and Tavily API keys. Put them in `.env`. Write the quota limits shown in the consoles into `docs/spikes.md`.
2. Run each spike script (including `s7_quota_probe.py`), fill the result table in `docs/spikes.md` and the measured limits in `docs/budget.md`.
3. Decide: main LLM provider, second LLM provider, embedding option.

**[CODEX]**
1. Create repo skeleton: `pyproject.toml` (uv), `Makefile`, `.gitignore`, `.env.example`, `docs/log.md`, empty package folders from AGENTS.md section 4, `frontend/` placeholder.
2. Write one small script per spike under `spikes/`, each printing timing and output, failing with a clear message if a key is missing:
   - `s1_gemini_structured.py`: structured (Pydantic) output and token usage metadata from Gemini.
   - `s2_groq_structured.py`: the same through Groq.
   - `s3_tavily_search.py`: one search request, print results and latency.
   - `s4_langgraph_interrupt.py`: pause with `interrupt`, resume with `Command(resume=...)`, using the Postgres checkpointer; kill and restart the process between pause and resume and show it still resumes.
   - `s5_langgraph_parallel.py`: fan-out of 3 parallel nodes (`Send`) with a concurrency limit of 2, then a join.
   - `s6_embeddings.py`: embed 10 English sentences with the candidate free options (Gemini embeddings, a small local model); print dimensions, time, and a similarity sanity check.
   - `s7_quota_probe.py`: send small requests at increasing rates to each configured provider (LLM and search), stop at the first 429, print the observed requests-per-minute headroom and any rate-limit headers.
3. Create `docs/spikes.md` with a results table template (spike, command, result, decision) and `docs/budget.md` with the call-estimate formula from SPEC section 13.7 and a table to fill (provider, documented RPM/daily limit, measured RPM, daily budget used by the project).

**Acceptance:** `make test` runs (empty ok). Each spike runs or fails with a clear message about the missing key or service. `docs/spikes.md` and `docs/budget.md` exist with measured limits filled in.

**Out of scope:** any product code.

---

## T01: Foundation (config, database, schemas, LLM layer)

**Model:** Sol for items 1 to 5 (compose, settings, models, schemas, Clock/IdGenerator). Astra for items 6 and 7 (provider interface and adapters, live-call layer) and their tests in item 8.

**Goal:** a running skeleton with typed schemas and a safe way to call LLMs.

**[CODEX]**
1. `docker-compose.yml` with Postgres and the backend service. `make up`, `make down`, `make run-backend`.
2. Settings loader (env based), `defaults` config from SPEC section 7, `pricing.json` (section 10.2), per-provider `rpm` and `daily_call_budget` settings (section 13.7).
3. SQLAlchemy models: `tasks`, `trace_events`, `approvals`. Tables created at startup. `GET /health`.
4. Pydantic schemas for everything in SPEC sections 2, 5.5, 6, 8.2, 10.1 and 12.1.
5. `Clock` and `IdGenerator` interfaces with real and fixed implementations.
6. LLM provider interface (`conductor/llm/base.py`) with Gemini and Groq adapters (structured output, usage metadata) and a scripted `FakeLLM`. Check current SDK docs; pin versions.
7. Shared live-call layer (SPEC section 13.4): limiter, backoff with jitter, disk cache, `live`/`replay` modes.
8. Tests: schema validation, cache key stability, limiter and backoff with a fake clock, replay miss fails, `FakeLLM` scripting.

**Acceptance:** `make up` then `curl localhost:8000/health` returns ok. `make lint` and `make test` pass. **[MANUAL]** one real structured call to the chosen provider through the live layer; the second identical call is served from the cache.

---

## T02: Tool registry and tools

**Model:** Astra for items 1, 3, 5 and 7 (registry, safety guards, sensitive-action gate, security tests). Sol for items 2, 4 and 6 (tool implementations, fixture content, in-memory recorder).

**Goal:** all tools work, are logged and safe.

**[CODEX]**
1. Tool registry per SPEC section 4.1 with schemas, allow-lists, rate limits, timeouts, structured errors.
2. Implement `web_search` (Tavily behind `SearchProvider`), `fetch_url`, `calculator`, `read_file`, `write_file`, `send_email` (simulated outbox).
3. Safety: SSRF guard (also after redirects), AST-based calculator, workspace path sandbox.
4. Fixture mode and fault injection (SPEC section 4.2). Create the fictional fixture set for the demo scenario (three cloud plans, search and page fixtures) plus fixtures for at least 6 more topics used by the golden set later.
5. Sensitive-action gate in the executor (SPEC section 4.3), emitting a gate signal when no approval exists.
6. A `TraceRecorder` interface with an in-memory implementation; every tool call emits a `tool_call` event.
7. Tests (no network): each tool, allow-list violations, rate limit, SSRF cases (private IPs, redirect to private IP, non-http schemes), path traversal cases, calculator edge cases (division by zero, huge exponents, forbidden syntax), fixture lookup, every fault mode, gate blocks `send_email` without approval.

**Acceptance:** `make test` passes. **[MANUAL]** with a real Tavily key, one `web_search` and one `fetch_url` run in `live` mode and print sensible results.

---

## T03: Planner and validator

**Model:** Astra for items 1 and 2 (supervisor prompt, planner, validator with cycle detection and retry). Sol for items 3, 4 and 5 (ordering helper, CLI command, tests).

**Goal:** a goal becomes a valid plan.

**[CODEX]**
1. Supervisor prompt `conductor/agents/prompts/supervisor_v1.md` implementing SPEC section 5.1, with an optional "Past experience" block (empty until T08).
2. Structured-output planner and the validator (SPEC section 6): range checks, unique ids, dependency existence, cycle detection, exactly one terminal subtask and it is a writer, no disconnected subtasks, specialist rules. One automatic retry with validation errors fed back; second failure raises `invalid_plan`.
3. Topological ordering helper that returns the ready set for given done subtasks.
4. `make run-cli ARGS="plan '<goal>'"` prints the plan and its validation result.
5. Tests with `FakeLLM`: valid plan, each validation failure, cycle, multiple terminal subtasks, non-writer terminal subtask, disconnected subtask, non-terminal writer subtask is allowed, retry success, retry failure, ready-set computation.

**Acceptance:** `make test` passes. **[MANUAL]** plan the demo scenario and 3 other goals with a real key; plans look sensible.

---

## T04: Graph core, specialists, parallel execution

**Model:** Astra for items 1, 2, 3 and 5 (graph, specialist loops, background execution and recovery, tests). Sol for item 4 (CLI run command).

**Goal:** an approved plan runs end to end without review or escalation yet.

**[CODEX]**
1. LangGraph state and graph: `intake -> plan -> validate_plan -> execute (parallel ready subtasks) -> synthesis -> deliver`. Postgres checkpointer. Concurrency limit `max_parallel`.
2. Researcher, Analyst and Writer nodes with prompts (`*_v1.md`) per SPEC section 5, a tool-calling loop respecting allow-lists and `max_tool_calls_per_subtask`, untrusted-data handling in prompts.
3. Task lifecycle endpoints: `POST /tasks`, `GET /tasks`, `GET /tasks/{id}`; background execution, `max_concurrent_tasks`, startup recovery of interrupted tasks.
4. `make run-cli ARGS="run '<goal>'"` runs a task and prints the result and totals.
5. Tests with `FakeLLM` and fixture tools: full run of the demo plan, parallelism (independent subtasks overlap), dependency order, tool allow-list enforcement inside the loop, restart recovery marks interrupted tasks.

**Acceptance:** `make test` passes. **[MANUAL]** run the demo scenario with a real key in fixture tools mode; a report appears in `workspace/<task_id>/report.md`.

---

## T05: Reviewer, retries and failure handling

**Model:** Astra for the whole task (conditional edges, reviewer prompt, failure accounting).

**Goal:** bad output is caught, failures are recovered.

**[CODEX]**
1. Reviewer node and prompt (`reviewer_v1.md`) with the four binary criteria and the verdict rule (SPEC section 5.5).
2. Conditional edges: reject -> specialist with feedback (max 2 cycles); specialist failure -> one retry with a different-approach hint; tool errors and timeouts handled as structured results, never crashes.
3. Task timeout and per-subtask failure accounting; counters stored in state.
4. For now, exhausted retries or review cycles mark the subtask `failed` and the task `failed` (human escalation comes in T06).
5. Tests with `FakeLLM`: accept path, reject then accept, reject exhausted, failure then successful retry, failure exhausted, tool fault injection modes, timeout.

**Acceptance:** `make test` passes. **[MANUAL]** inject `error_once` on `web_search` and run the demo; the task still completes.

---

## T06: Human-in-the-loop

**Model:** Astra for the whole task (interrupt/resume, approval semantics, gate wiring, restart tests). Review the diff yourself.

**Goal:** the system stops at the right moments and resumes correctly.

**[CODEX]**
1. Escalation triggers and level mapping (SPEC section 8.1), including `notify` for `budget_exceeded`.
2. Pause with `interrupt`; `approvals` table; approval object with full context (SPEC section 8.2).
3. Endpoints: `GET /approvals`, `GET /approvals/{id}`, `POST /approvals/{id}` with approve / modify / reject semantics exactly as SPEC section 8.3; payload validation (plan re-validation, tool argument validation).
4. Wire `send_email` through the gate: the first attempt creates an approval; approve runs the tool with approved args; modify runs with new args; reject skips the subtask with a warning.
5. Replace the T05 "exhausted means failed" behavior with the `repeated_subtask_failure` and `low_review_score` approvals.
6. Pending approvals survive a restart: tests rebuild the app against the same database and resume.
7. Tests: every trigger x decision combination, invalid payload keeps approval pending, double resolve returns 409, restart resume, a prompt-injected "send this email now" in a page fixture never executes the tool without approval.

**Acceptance:** `make test` passes. **[MANUAL]** run the demo, then approve the email via `curl` and confirm `workspace/outbox/` contains the file; repeat with reject.

---

## T07: Trace, cost and live events

**Model:** Astra for items 1, 3 and 5 (tracing across the graph, SSE with replay, tests). Sol for items 2 and 4 (cost calculator, masking helpers).

**Goal:** every decision is recorded and streamable.

**[CODEX]**
1. DB-backed `TraceRecorder`; middleware or decorators so every node, LLM call, tool call, review, approval and memory event is recorded with parent ids, latency, tokens, cost (SPEC section 10).
2. Cost calculator from `pricing.json`; unknown model warning event; `tokens_estimated` fallback.
3. Endpoints: `GET /tasks/{id}/trace`, `GET /tasks/{id}/events` (SSE with replay of past events), `GET /events` (global SSE), `GET /analytics/summary`.
4. Masking helpers (SPEC section 14) applied before trace writes; truncation with the `truncated` flag.
5. Tests: trace tree shape for a full run, parent/child correctness, cost math, SSE ordering and replay of past events, masking of keys and emails, analytics aggregates on a seeded database.

**Acceptance:** `make test` passes. **[MANUAL]** run a task and watch `curl -N localhost:8000/tasks/<id>/events` stream live.

---

## T08: Long-term memory -> M1

**Model:** Astra for items 2 and 3 (extraction prompt and step, retrieval and injection into planning). Sol for items 1, 4 and 5 (embedding provider and Chroma store, endpoints, tests).

**Goal:** the system uses what it learned.

**[CODEX]**
1. `EmbeddingProvider` interface with the option chosen in T00 and a deterministic fake for tests. Chroma embedded persistent store.
2. Extraction step after `completed` tasks (SPEC section 9.1) with a prompt (`memory_extract_v1.md`); masking applied.
3. `retrieve_memory` node before planning, injection into the planner prompt, `memory_retrieved` and `memory_written` trace events; `use_memory=false` skips both retrieval and writing (SPEC section 9.2).
4. Endpoints: `GET /memories`, `DELETE /memories/{id}`, `DELETE /users/{user_id}/memories`, `POST /admin/reset`.
5. Tests: write then retrieve, relevance threshold, `use_memory=false` (nothing read, nothing stored), user isolation, deletion, masking, injection appears in the planning prompt (assert on the prompt sent to `FakeLLM`).

**Acceptance:** `make test` passes; M1 criteria met. **[MANUAL]** run two similar tasks in a row; the second plan visibly uses the first one's lesson and the trace shows which memory was used.

---

## T09: UI 1, shell, design system, live run view

**Model:** Astra for items 2, 4 and 5 (design tokens and shell, React Flow run view, SSE client and reducer). Sol for items 1, 3, 6 and 7 (scaffold, tasks screen, Vitest, compose entry).

**Goal:** the project's showcase screen works and looks good.

**[CODEX]**
1. Scaffold `frontend/` (Vite, React, TypeScript strict, Tailwind, shadcn/ui, TanStack Query, Framer Motion, React Flow). Bundle fonts. `make run-frontend`, `make gen-types`.
2. Design tokens and theme (dark default, light toggle) per SPEC section 11.2; app shell with sidebar, top bar, SSE connection indicator.
3. Tasks screen: list, "New task" form with example goal chips, empty/loading/error states.
4. Run view: React Flow plan graph with live status updates from SSE, stage bar, event timeline, detail drawer, deliverable panel.
5. SSE client with reconnect and an event-to-state reducer.
6. Vitest: reducer, status mapping, smoke render of both screens with mocked API.
7. Add the frontend to `docker-compose.yml` (static build served by a small web server).

**Acceptance:** `make lint` and `make test` pass. **[MANUAL]** open the app, submit the demo goal, watch nodes change status live, open a node's detail drawer. Write any visual or usability issue to `docs/log.md`.

---

## T10: UI 2, approvals, trace explorer, analytics, memory -> M2

**Model:** Astra for items 2, 3 and 6 (approvals screen, trace explorer, polish pass). Sol for items 1, 4, 5 and 7 (fix list, analytics charts, memory screen, Vitest).

**Goal:** the whole demo can be run and controlled from the browser.

**[CODEX]**
1. Fix the issues listed in `docs/log.md` from T09.
2. Approvals screen per SPEC section 11.1: queue with badge, detail view, JSON viewer with edit mode for modify, approve/modify/reject with optional note, keyboard shortcuts, error handling for `422` and `409`.
3. Trace explorer: tree table, expandable input/output and prompt/response, filters.
4. Analytics: summary cards and charts (Recharts) from `/analytics/summary`.
5. Memory screen: search, delete one, delete all with confirmation.
6. Polish pass: consistent empty/loading/error states, motion, focus states, responsive down to 1024 px.
7. Vitest: approval form validation, trace tree rendering, each new page smoke render.

**Acceptance:** `make lint` and `make test` pass. **[MANUAL]** run the demo scenario only from the browser: submit, watch, approve the email, open the trace, view analytics, check memory. Note remaining rough edges in `docs/log.md`.

---

## T11: Golden task set, eval runner, reviewer set, judge

**Model:** Astra for items 1 to 4 (task drafting and fixtures, eval runner, reviewer set, judge). Sol for item 5 (Makefile targets).

**Goal:** first measurement and the baseline report.

**[CODEX]**
1. Task schema, loader and validation (SPEC section 12.1). Draft **24** tasks in `datasets/tasks/dev.jsonl` and `test.jsonl` following the category counts; create every fixture they need; split by goal text; script that checks no leakage between splits.
2. Eval runner `eval/run_tasks.py`: runs tasks in fixture tools mode with scripted approvals, a fixed clock and id generator, evaluates deterministic checks, writes the report (SPEC section 13.1). Support `--repeat N`, `--limit`, `EVAL_MODE`, `--dry-run` (estimated call count and duration, SPEC section 13.7) and the daily-budget refusal with `--force`. Reports include `n` and 95% Wilson confidence intervals for every rate (SPEC section 13.2).
3. Reviewer set: draft 20 cases in `datasets/reviewer/cases.jsonl` and `eval/run_reviewer.py` computing catch rate and false-reject rate.
4. Judge module (SPEC section 13.3), versioned prompt, binary criteria; `eval/judge_calibration.py` and a draft `eval/judge_calibration.jsonl` (20 examples).
5. `make eval-smoke` (8 tasks), `make eval-tasks`, `make eval-reviewer`.

**[MANUAL]** skim the drafted tasks and calibration labels once and delete or fix anything unrealistic or wrong (about 15 minutes). This is the only review step; the numbers in the CV depend on these labels being right.

**Acceptance:** `make eval-tasks` and `make eval-reviewer` write reports under `reports/`; commit them as the baseline. `make test` passes.

---

## T12: Memory eval, repeats, error analysis, improvement -> M3

**Model:** Astra for items 1 and 4 (memory eval and threshold tuning, prompt v2 proposal and comparison). Sol for items 2, 3 and 5 (provider comparison runs, failure export script, thresholds and gate checker).

**Goal:** completed measurements and one measured improvement.

**[CODEX]**
1. `make eval-memory`: memory pairs run with and without memory (`use_memory=false` for the baseline); report `memory_hit_rate` and `memory_plan_uplift` with per-pair outcomes, labeled "indicative only" (2 pairs); tune `memory_min_relevance` on dev only.
2. Run the dev set with 2 LLM provider/model setups, 3 repeats (reduce repeats, not tasks, if the measured budget requires it; split the run across days if needed, SPEC section 13.7). Report all SPEC section 13.2 metrics, including cost by agent and p50/p95, with `n` and confidence intervals.
3. Script that exports all failed tasks to `reports/failures.md` with the trace summary, expected vs actual, and an automatic failure class (`invalid_plan`, `wrong_tool`, `reviewer_miss`, `reviewer_false_reject`, `escalation_miss`, `unrecovered_tool_failure`, `other`) plus per-class counts.
4. Propose one prompt change that targets the largest failure class (write the proposal into `docs/log.md` and wait for the human to approve it). After approval, create the v2 prompt, compare v1 vs v2 on dev, and run the held-out test split **once** for the final numbers.
5. Create `eval/thresholds.json` and the gate checker (SPEC section 13.5).

**Acceptance:** reports for memory, provider comparison, failures and v1 vs v2 committed. The test split was evaluated once. Gate checker runs.

---

## T13: E2E tests, CI, security tests, packaging

**Model:** Astra for items 1 and 2 (E2E and security tests). Sol for items 3 and 4 (CI workflow, full compose, `make demo`).

**Goal:** the project is safe, tested and one command away from running.

**[CODEX]**
1. E2E tests through the HTTP API with `FakeLLM` and fixture tools: full demo run; review reject then accept; tool failure recovery; each approval trigger with approve/modify/reject; restart while an approval is pending; memory improves a repeated task; concurrent tasks respect limits.
2. Security tests per SPEC section 14: SSRF, path traversal, injected page leading to an approval (never an email), log and trace scan for raw API keys and raw email addresses. Verify once that the scan fails when you deliberately log a raw key (then revert).
3. `.github/workflows/ci.yml` per SPEC section 13.6; small committed replay cache for the smoke set; frontend build in CI; README CI badge.
4. Full `docker-compose.yml` (Postgres, backend, frontend) with healthchecks; seed data; `make demo` that starts the stack (if needed), runs the showcase scenario, auto-approves nothing, prints the approval URL and waits.

**Acceptance:** CI green on GitHub. `make test` passes. **[MANUAL]** on a clean checkout: `make setup && make up && make demo`, then complete the run in the browser.

---

## T14: README

**Model:** Sol.

**[CODEX]** draft README: problem, architecture diagram (Mermaid), screenshots placeholder list, quick start, commands, results tables **pulled from committed reports**, findings, limitations, "Security and limits" section, repo layout.

**Acceptance:** a person who has never seen the project can set it up from the README. Every number in the README appears in a file under `reports/`.

---

## T15: Demo and final release -> M4

**Model:** Sol.

**[CODEX]**
1. `docs/demo-script.md`: the exact order of the 3-5 minute demo (submit goal, parallel specialists, reviewer catches an issue, memory informs a plan, human approves the email, trace explorer, analytics, eval summary).
2. Export 2 example traces from a real run to `docs/examples/` (masked).
3. Check `.env.example` completeness, remove dead code and spikes that are not needed, make sure `make setup && make up && make test` works from a fresh clone, tag `v1.0`.

**[MANUAL]** record the demo video and link it in the README. Fresh clone in a new folder, follow the README exactly, run a task. Write the CV lines using the real numbers from `reports/`.

**Acceptance:** fresh clone works end to end.

---

## Optional: T16 Replay (time travel)

**Model:** Astra.

Only if everything above is done. **[CODEX]** use LangGraph checkpoint history to re-run a task from a chosen step with a modified input; UI diff view between the original and the replayed run. Add tests for replay determinism with `FakeLLM`.

---

## Cut order if behind schedule

1. T16 replay
2. Second LLM setup in T12
3. Light theme and analytics polish in T10
4. Memory page in T10 (keep the API)

**Never cut:** plan validator, sensitive-action gate and its tests, reviewer, approvals flow, trace, golden set (min 16 tasks), baseline and final eval reports, README, demo video.

## Parking lot (not in v1)

Redis/Celery, code-execution sandbox, MCP tools, OpenTelemetry export, memory scoring/consolidation/expiration, "take over" approval level, human-agent chat panel, multi-user auth, cloud deploy, real email sending.
