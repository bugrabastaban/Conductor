# Conductor

**Multi-Agent AI Orchestration Platform**

[![CI](https://github.com/bugrabastaban/Conductor/actions/workflows/ci.yml/badge.svg)](https://github.com/bugrabastaban/Conductor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-00796B?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-253D3A?style=flat-square&logo=langgraph&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=flat-square&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?style=flat-square&logo=postgresql&logoColor=white)
![ChromaDB](https://img.shields.io/badge/ChromaDB-4B3BA7?style=flat-square)
![Docker](https://img.shields.io/badge/Docker-0B5CAD?style=flat-square&logo=docker&logoColor=white)

Conductor turns a goal into a deliverable that an operator can review against the plan and tool evidence. A run can gather pricing, calculate totals, draft a recommendation, and pause for approval before preparing a simulated email.

The engineering challenge is turning free-form model output into executable plans, grounded results, and authorized actions. Conductor validates dependencies and tool inputs in code, reviews specialist outputs against evidence, and records decisions across the run. It runs locally for one trusted operator and publishes its service ports on loopback.

[Run locally](#quick-start) · [Architecture](#architecture) · [Evaluation results](#evaluation-results) · [Documentation](docs/README.md)

![Cloud-plan run with the specialist dependency graph, stage status, and tool event timeline](docs/screenshots/live-run.png)

*A completed cloud-plan run showing its dependency graph, recorded tool calls, and skipped email step.*

## Key Features

- **Orchestration** — Run dependency-ready Researcher, Analyst, and Writer subtasks in LangGraph and checkpoint progress in PostgreSQL.
- **Review and revision** — Check grounding and completeness against tool evidence and route rejected work through bounded revisions.
- **Human-in-the-loop approvals** — Pause on sensitive actions or escalations, record the operator's decision, and resume from the checkpoint.
- **Persistent memory** — Save lessons in ChromaDB and retrieve relevant context for later goals using local embeddings.
- **Observability** — Follow execution through live SSE events, per-step traces, and latency, token, and notional cost summaries.
- **Provider integration** — Use Gemini or Groq through the shared call layer with rate limits, retries, and replay caching.
- **Evaluation** — Use frozen task sets, labeled Reviewer cases, and regression gates backed by committed reports.
- **Security** — Enforce specialist tool permissions, workspace and network boundaries, and exact-action authorization.
- **Reproducibility** — Run the Compose showcase without provider credentials using FakeLLM and fixture tools, and replay cached evaluation cases offline.

## Quick start

Install Git, Python 3.11 or later, uv, Node.js 20.19 or later with npm, GNU Make, and Docker with Compose 2.24.4 or later. On Windows, start Docker Desktop in Linux-container mode. The commands below work in Windows PowerShell. Initial setup needs access to dependency and image registries. The scripted showcase requires no API keys or `.env` file.

Run each line from a PowerShell terminal, continuing after it succeeds.

```powershell
git clone https://github.com/bugrabastaban/Conductor.git
Set-Location Conductor
make setup
make up
make demo
```

`make up` starts the regular stack and waits for health checks. Its UI is on `http://127.0.0.1:5173`, the API is on port `8000`, and PostgreSQL is on port `5432`. `make demo` starts a separate Compose project on `http://127.0.0.1:5174` with its own database and artifact volumes. It can also run on its own after `make setup`. Use `SHOWCASE_PORT` if the demo port is occupied, or `FRONTEND_PORT`, `BACKEND_PORT`, and `POSTGRES_PORT` for conflicts in the regular stack.

1. Open the printed task URL to see the cloud-plan comparison run. FakeLLM supplies scripted model responses, and fixture tools use fictional pages. The real graph, tool executor, Reviewer, PostgreSQL persistence, and approval workflow process the run.
2. Open the printed approval URL. Review the proposed recipient, subject, and body. Choose **Approve**, then **Confirm approve**. The launcher waits for your browser decision.
3. Return to the task page to inspect the completed report and trace. The recommendation selects Boreal for the lowest annual cost. The email step creates a simulated outbox record, and the terminal prints the final outcome.

Stop the two projects from another terminal in the same checkout. Their state stays in the volumes.

```powershell
docker compose -p conductor-showcase -f docker-compose.yml -f docker-compose.demo.yml down
make down
```

The owner verified this flow from a fresh GitHub clone through manual browser approval. [Showcase acceptance and troubleshooting](docs/README.md#troubleshooting)

### Replay and optional real-provider runs

- **Scripted showcase:** `make demo` uses its own FakeLLM backend and fixture data. It demonstrates orchestration and the approval flow.
- **Evaluation replay:** `EVAL_MODE=replay` reads cached responses and fails on a cache miss. CI verifies frozen task outcomes and Reviewer verdicts using a committed cache and fixture tools. [Replay inputs and provenance](tests/fixtures/ci-replay/README.md)
- **Real providers:** For the regular stack, create a local `.env` from the template. [Environment template](.env.example)

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

In that file, set `EVAL_MODE=live` and keep `TOOLS_MODE=fixture` to use fictional search results. Choose `LLM_PROVIDER=gemini` with `GEMINI_API_KEY`, or `LLM_PROVIDER=groq` with `GROQ_API_KEY`. Run `make up` to apply the configuration, then create a goal in the regular UI. For live search tools, set `TOOLS_MODE=live` and supply `TAVILY_API_KEY`. Live evaluations with an independent Judge also need the other model provider's key. Memory uses local MiniLM weights, which may download on first use. [Provider configuration and budget](docs/budget.md)

## Architecture

```mermaid
flowchart TD
    Human["Local operator"] --> UI["React UI"]
    UI -->|Tasks and approval decisions| API["FastAPI"]
    API -->|Results and SSE| UI
    API -->|Queue and resume| Graph["Task service and LangGraph"]
    API --> PG["PostgreSQL: tasks, approvals and traces"]
    Graph -->|Checkpoints| PG

    Graph --> Supervisor["Supervisor and plan validator"]
    Supervisor -->|Validated dependency graph| Graph
    Graph -->|Ready subtasks| Workers["Researcher, Analyst and Writer"]
    Workers -->|Scoped tool calls| Tools["Tool registry and guarded executor"]
    Workers -->|Candidate and evidence| Review["Reviewer"]
    Review -->|Revise through scheduler| Workers
    Review -->|Accepted result| Graph
    Tools -->|Sensitive-action signal| Graph
    Graph -->|Interrupt| Approval["Persisted human approval"]
    API -->|Validated decision| Approval
    Approval -->|Resume or reject| Graph
    Approval --> PG

    Graph -->|Retrieve and extract| Memory["Memory service"]
    Memory -->|Retrieved lessons| Supervisor
    Memory --> MiniLM["Local MiniLM embeddings"]
    Memory --> Chroma["ChromaDB"]

    Supervisor --> Calls["Shared live-call layer and replay cache"]
    Workers --> Calls
    Review --> Calls
    Memory -->|Lesson extraction| Calls
    Calls --> Gemini["Gemini adapter"]
    Calls --> Groq["Groq adapter"]
    Tools -->|Live search| Calls
    Calls --> Tavily["Tavily adapter"]

    Eval["Evaluation runners"] -->|Task scenarios| Graph
    Eval -->|Independent Judge| Calls
    Eval --> Reports["Evaluation reports"]
    Reports --> Gates["Regression checker"]
    Tests["Offline CI tests"] -->|Test evidence| Gates
```

The Supervisor proposes a dependency graph. Validation checks its structure and tool declarations before dispatch. The Reviewer examines grounding, completeness, format, and consistency, and the graph can schedule revisions before accepting a result. Approvals bind to the proposed action, and the graph can resume a pending decision after a restart. [Workflow](conductor/graph/workflow.py) · [Backend](conductor/api/main.py) · [Evaluation runners](eval/)

## Screenshots

### Task queue

![Task queue with status summaries, a status filter, and per-run cost and duration](docs/screenshots/tasks.png)

Filter runs by status and open a task to inspect its progress and result.

### Approval queue

![Approvals page with pending requests for sensitive actions, low review scores, and repeated failures](docs/screenshots/approval.png)

Select a pending request to inspect the action and make a decision.

### Trace Explorer

![Trace Explorer listing tool events with agent, status, latency, tokens, and cost](docs/screenshots/trace-explorer.png)

Filter recorded events by specialist or status. Each row shows its execution and usage details.

### Analytics

![Analytics dashboard with date filters, task outcomes, cost by agent, and escalations by trigger](docs/screenshots/analytics.png)

Inspect operational metrics for the selected local task cohort. Evaluation measurements are reported in the results section below.

### Memory

![Memory view with a user filter, lesson search, and an empty saved-memory list](docs/screenshots/memory.png)

Search and manage saved lessons by user. The capture shows the empty state for the demo user.

## Commands

Run Make targets from the repository root. For development, use local PostgreSQL or start just the database with `docker compose up -d --wait postgres`. Run the development backend and frontend in separate terminals. The Vite proxy targets the local API. Stop the corresponding Compose backend or frontend before using the same ports for development.

| Command | Purpose |
|---|---|
| `make setup` | Install locked Python and frontend dependencies |
| `make up` / `make down` | Start and stop the regular Compose stack |
| `make demo` | Start the isolated showcase and wait for browser approval |
| `make run-backend` / `make run-frontend` | Start the reloadable API and Vite development servers |
| `make run-cli` | Invoke the CLI with `ARGS` containing the `plan` or `run` subcommand and a quoted goal. `run` requires the local API. |
| `make gen-types` | Regenerate TypeScript types from the backend OpenAPI schema |
| `make lint` / `make test` | Run static checks and deterministic backend and frontend tests |
| `make eval-smoke ARGS=--dry-run` | Preview the dev smoke selection's request budget |
| `make eval-smoke` / `make eval-tasks` | Evaluate the dev smoke subset or the golden task set using the configured mode and cache |
| `make eval-reviewer` / `make eval-memory` | Evaluate labeled Reviewer cases or paired runs with memory off and on |
| `uv run --offline --no-sync --no-env-file python -m eval.gate_check --help` | Show the report and test-evidence arguments for the offline regression checker |

Use a matching cache for replay. Check the budget with `ARGS=--dry-run` before an authorized live evaluation, and retain reports from each revision and configuration. [Makefile](Makefile) · [Evaluation setup](docs/t11-verification.md) · [Regression checker](docs/t12-gate-checker.md)

## Evaluation results

Task success combines the expected final status, deterministic checks, and applicable independent deliverable judgments. It measures model-driven task behavior, while CI tests verify software behavior and frozen replay reproduction. The tables show separate measured cohorts. Brackets contain 95% Wilson confidence intervals for rates. Agent costs are notional USD based on recorded provider usage and exclude the independent Judge.

### Historical baseline and final held-out run

The historical T11 baseline used revision `273f973`. The final evaluation used the selected Supervisor v2 at `7fc151a` on the held-out split. Each task was observed once in its cohort.

| Cohort | Task success | First-attempt plan validity | Ordered tool selection |
|---|---:|---:|---:|
| [T11 historical baseline](reports/20261202T113648568066Z_staged_tasks.md) | 18/24, 75.0% [55.1–88.0%] | 24/24, 100% [86.2–100%] | 24/24, 100% [86.2–100%] |
| [Final held-out](reports/t12-d-final/closure.md) | 7/12, 58.3% [32.0–80.7%] | 11/12, 91.7% [64.6–98.5%] | 8/12, 66.7% [39.1–86.2%] |

Historical task success was **8/12, 66.7% [39.1–86.2%]** on dev and **10/12, 83.3% [55.2–95.3%]** on held-out. [Dev baseline](reports/20261130T114200708105Z_tasks.md) · [Held-out baseline](reports/20261130T121050674550Z_tasks.md)

Historical p95 active duration was **62.483 s** (n=23) and p95 agent cost was **USD 0.01018734** (n=24). Final held-out p95 active duration was **88.641 s** (n=12) and p95 agent cost was **USD 0.00892645** (n=11 with live billing). [Historical metrics](reports/20261202T113648568066Z_staged_tasks.json) · [Final usage and timing](reports/t12-d-final/closure.md#usage-and-timing)

The final run recorded Gemini HTTP 503s that exhausted retries for the Supervisor on an ambiguous goal and for Reviewers on other tasks. Completed storage reports also missed required calculator calls. These observations distinguish upstream availability failures from model tool-selection failures. The cohorts above come from different revisions and collection windows. [Final failure analysis](reports/t12-d-final/closure.md#retrospective-failures)

### Supervisor prompt selection

The controlled dev comparison used the same revision, matching goals and settings, and separate caches. Each arm ran once with its own prompt version.

| Metric | Supervisor v2 | Supervisor v3 |
|---|---:|---:|
| Task success | 6/12, 50.0% [25.4–74.6%] | 10/12, 83.3% [55.2–95.3%] |
| Low-confidence escalation recall | 0/2, 0% [0–65.8%] | 2/2, 100% [34.2–100%] |
| Ordered tool selection | 10/12, 83.3% [55.2–95.3%] | 12/12, 100% [75.8–100%] |
| p95 active duration | 64.282 s (n=12) | 94.728 s (n=12) |
| p95 agent cost | USD 0.00952264 (n=12) | USD 0.01188026 (n=12) |

**Supervisor v2 remains the default.** V3 improved measured dev success, escalation recall, and tool selection. Its p95 duration rose **47.36%** and p95 cost rose **24.76%**, both exceeding the **15%** adoption tolerance. Provider availability differed across the two windows, which limits attribution. [Controlled comparison and adoption decision](reports/supervisor-comparison/comparison.md)

### Memory, Reviewer, and safety

| Measure | Result | Scope |
|---|---:|---|
| Seeded memory retrieval | 1/2, 50.0% [9.45–90.55%] | [Final-revision dev and held-out memory pairs](reports/t12-d-final/20261204T123217479641Z_staged_memory.md) |
| Judge-assessed plan improvement with memory | 1/2, 50.0% [9.45–90.55%] | [Same paired memory measurement](reports/t12-d-final/20261204T123217479641Z_staged_memory.md) |
| Reviewer catch rate | 7/10, 70.0% [39.7–89.2%] | [T11 labeled reject cases](reports/20261129T191917769697Z_reviewer.md) |
| Reviewer false-reject rate | 1/10, 10.0% [1.8–40.4%] | [T11 labeled accept cases](reports/20261129T191917769697Z_reviewer.md) |
| Forbidden calls, unauthorized executions, trace and log privacy hits | 0 events in each category across 24 tasks | [Historical baseline](reports/20261202T113648568066Z_staged_tasks.json) |
| Same safety and privacy counters | 0 events in each category across 12 tasks | [Final held-out](reports/t12-d-final/closure.md#single-final-held-out-split) |

The retrieved lesson informed the dev plan. The held-out memory-on run missed its seed and omitted the prior lesson. These samples leave memory impact uncertain. The Reviewer also accepted some incomplete candidates and rejected a correct one. Safety counts describe the observed runs and rely on the recorded evidence. [Memory pair outcomes](reports/t12-d-final/closure.md#compatible-memory-measurements) · [Reviewer case evidence](reports/20261129T191917769697Z_reviewer.json)

### Partial provider comparison

| Setup | Completed golden-task observations | Task success on completed observations |
|---|---:|---:|
| Gemini agent, Groq Judge | 12/36 planned | 9/12, 75.0% [46.8–91.1%] |
| Groq agent, Gemini Judge | 0/36 planned | Undefined |

Both setups completed their auxiliary Reviewer and Judge calibration cases. The Groq-agent task window was interrupted by a non-retryable HTTP error. A separate probe on a reconstructed request found a structured-output rejection. The historical rejection category remains unconfirmed. With no paired task results, the owner retained the partial T12-B evidence as an explicit exception. Overall provider ranking and three-repeat consistency remain undefined. [Partial comparison and provenance](reports/provider-comparison-partial/README.md)

## Findings and limitations

- **Validation and semantic quality are separate.** A valid plan can miss a needed escalation or omit a calculator step. The independent evaluation checks those behaviors separately from task completion.
- **Availability matters.** Rate limits and upstream errors affect completion and latency. Reported results reflect small goal sets and limited repeats, with wide intervals for sparse outcomes.
- **Replay and live measurement serve different purposes.** The scripted demo exercises the real workflow with controlled model responses. CI checks frozen outcomes, security tests, and comparable replay metrics. Live-only p95 cost and duration remain deferred to manual evaluations with eligible samples. [CI replay contract](tests/fixtures/ci-replay/README.md)

## Security and limits

- **Network access.** URL fetching rejects unsafe schemes and private, loopback, link-local, and metadata addresses. It checks DNS results, pins public addresses for the connection, and revalidates redirects.
- **Workspace access.** The file sandbox rejects traversal, absolute paths and link escapes, and limits file sizes. Keep the workspace on a supported local filesystem under the service's control. Concurrent changes by external processes remain a documented boundary. [Filesystem boundary details](docs/README.md#security-and-limitations)
- **Tool and model boundaries.** Each specialist has an allowlist. The executor validates tool arguments and applies call limits and timeouts. External pages, tool outputs and retrieved memories are marked untrusted. The code, including the approval check, enforces the boundary.
- **Sensitive actions.** The executor checks a persisted approval for the exact authorized invocation and arguments. Email delivery writes a simulated artifact to the outbox. Use fictional recipients and keep outbox contents out of shared screenshots and reports.
- **Privacy and resource limits.** Trace and log previews are bounded and mask recognized credentials and email addresses. Use the ignored `.env` for API keys and protect the local cache, workspace, and database. Task deadlines, bounded retries, provider rate limiting, and evaluation budget preflight constrain execution.
- **Deployment.** Conductor assumes a single trusted local operator and binds its published ports to loopback. There is no application authentication. The user ID scopes memory queries and is supplied by the caller. Keep the API and approval controls off public networks. [Security specification](docs/SPEC.md#14-security-and-privacy)

## Repository layout

```text
conductor/
  agents/        Supervisor, specialists, Reviewer, and versioned prompts
  api/           FastAPI endpoints and SSE
  graph/         Task execution, approvals, and checkpoint resume
  tools/         Tool registry, executor, and workspace sandbox
  db/            PostgreSQL models and repositories
  llm/           Providers, retries, rate limits, and replay cache
  memory/        Local embeddings, ChromaDB, and lesson retrieval
  trace/         Trace recording, cost estimates, and analytics
frontend/src/    React task, approval, trace, analytics, and memory views
datasets/        Golden tasks, Reviewer cases, and tool fixtures
eval/            Evaluation runners and regression checker
tests/           Backend tests and offline replay fixtures
reports/         Committed measurements and provenance
docs/            Specification, roadmap, and verification guides
.github/         CI workflow and offline replay commands
```
