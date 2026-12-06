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

Conductor turns a goal into a plan, assigns steps to specialist agents, and checks their work against tool results. A run can gather prices, calculate totals, draft a recommendation, and pause for approval before preparing a simulated email. The UI shows the plan, tool calls, and decisions that led to the final report.

[Run locally](#quick-start) · [Architecture](#architecture) · [Evaluation results](#evaluation-results) · [Documentation](docs/README.md)

![Completed cloud-plan run showing the specialist graph, stage status, and tool timeline](docs/screenshots/live-run.png)

*Cloud-plan comparison with a completed report and a skipped email step.*

## Key Features

- **Orchestration and review.** LangGraph schedules Researcher, Analyst, and Writer steps by dependency. The Reviewer checks each result and can request revisions up to a configured limit.
- **Human approval.** Sensitive tools pause until the operator approves the exact arguments. PostgreSQL checkpoints allow a pending run to resume after restart.
- **Persistent memory.** ChromaDB stores lessons from completed runs. Local MiniLM embeddings retrieve relevant lessons for later plans.
- **Observability.** The React UI streams progress and shows tool results, review decisions, token usage, latency, and notional cost.
- **Providers and evaluation.** Gemini and Groq use a shared call layer for per-provider rate limits, retries, and cached replay. A fixed task set and an independent Judge measure behavior across runs.
- **Security and reproducibility.** Specialist tool permissions, SSRF checks, and a file sandbox restrict execution. Compose and fixture tools support a credential-free showcase.

## Quick Start

Install Git, Python 3.11+, uv, Node.js 20.19+ with npm, GNU Make, and Docker with Compose 2.24.4+. On Windows, use Docker Desktop in Linux-container mode. Setup downloads dependencies and images. The showcase requires no API keys or `.env` file.

Run each line in PowerShell from the parent folder where you want the clone.

```powershell
git clone https://github.com/bugrabastaban/Conductor.git
Set-Location Conductor
make setup
make demo
```

1. Open the printed task URL for the fictional cloud-plan comparison. The showcase uses scripted model responses and fixture tools through the regular backend and UI.
2. Open the printed approval URL. Review the recipient, subject, and body, then select **Approve** and **Confirm approve**.
3. Return to the task page to inspect the report, the Boreal recommendation, and the simulated email step. The launcher prints the final result.

The showcase runs on `http://127.0.0.1:5174` with its own database and workspace. Stop it from the clone with the command below. Its volumes retain state.

```powershell
docker compose -p conductor-showcase -f docker-compose.yml -f docker-compose.demo.yml down
```

The workflow was verified from a fresh clone through manual browser approval. The regular stack, port overrides, cached replay, and live setup are covered in the [command guide](docs/commands.md).

## Architecture

```mermaid
flowchart TD
    UI["React UI"] -->|Goals and decisions| API["FastAPI"]
    API -->|Start or resume| Scheduler["LangGraph scheduler"]
    Scheduler -->|Request a plan| Planner["Supervisor and plan validation"]
    Planner -->|Validated plan| Scheduler
    Scheduler -->|Ready steps| Specialists["Researcher, Analyst, Writer"]
    Specialists --> Tools["Guarded tools"]
    Specialists -->|Output and evidence| Review["Reviewer"]
    Review -->|Accept or request a revision| Scheduler
    Tools -->|Sensitive action| Approval["Human approval"]
    Scheduler -->|Pause and checkpoint| Approval
    API -->|Record decision| Approval
    Approval -->|Resume or stop| Scheduler
    Scheduler --> Store["PostgreSQL and ChromaDB"]
    Planner --> Models["Gemini or Groq"]
    Specialists --> Models
    Review --> Models
```

The Supervisor returns a structured plan, which code validates before dispatch. Review and approval decisions determine which steps can continue. See the [detailed architecture and source map](docs/architecture.md).

## Evaluation Results

- **What was measured.** A task passes when it meets the expected status, required actions, and applicable independent deliverable checks.
- **Observed results.** The initial baseline and final held-out evaluation ranged from 58.3% to 75.0%. The two matched development arms ranged from 50.0% to 83.3%.
- **Main limits.** Each cohort ran once per task. Small samples and changing provider availability limit what the differences tell us.

| Evaluation | Dataset and window (UTC) | Revision | Task success |
|---|---|---|---:|
| [Initial baseline](reports/20261202T113648568066Z_staged_tasks.md) | Dev and held-out, Nov 30, 2026 | `273f973` | 18/24 (75.0%) |
| [Final held-out evaluation](reports/t12-d-final/closure.md#single-final-held-out-split) | Held-out, Dec 4, 2026 | `7fc151a` | 7/12 (58.3%) |
| [Supervisor v2](reports/supervisor-comparison/comparison.md) | Matched dev, Dec 3, 2026 | `7fc151a` | 6/12 (50.0%) |
| [Supervisor v3](reports/supervisor-comparison/comparison.md) | Matched dev, Dec 4, 2026 | `7fc151a` | 10/12 (83.3%) |

**Five held-out tasks were unsuccessful.** Three exhausted retries after Gemini HTTP 503 responses, one during planning and two during review. Two completed their reports but missed required calculator calls. The initial baseline and the final held-out evaluation ran on different revisions and dates. [Failure evidence](reports/t12-d-final/closure.md#retrospective-failures)

All four rows used Gemini `gemini-3.5-flash-lite` for agents and Groq `openai/gpt-oss-120b` as the independent Judge. [Model metadata and full results](docs/evaluation.md)

**Supervisor v2 remains the default.** Although v3 passed more matched dev tasks, its p95 active duration rose 47.36% and p95 agent cost rose 24.76%. Both exceeded the predefined 15% limit. [Comparison and decision](reports/supervisor-comparison/comparison.md#decision-and-final-measurement)

The reverse-provider comparison stopped at a non-retryable Groq HTTP 400 before it produced a completed task observation. [Partial comparison report](reports/provider-comparison-partial/README.md)

## Additional Screenshots

<details>
<summary>Task queue and approvals</summary>

![Task queue with status filters, costs, and durations](docs/screenshots/tasks.png)

*Browse persisted runs and open a task to see its result.*

![Approval queue with pending requests](docs/screenshots/approval.png)

*Inspect proposed actions and decide whether they should proceed.*

</details>

<details>
<summary>Trace Explorer, analytics, and memory</summary>

![Trace Explorer with tool events, timing, and usage](docs/screenshots/trace-explorer.png)

*Inspect tool calls and agent activity for a run.*

![Analytics dashboard with costs and approval triggers](docs/screenshots/analytics.png)

*Explore costs, task outcomes, and escalations for the selected local cohort.*

![Memory view with search and an empty saved-memory list](docs/screenshots/memory.png)

*Search and manage saved lessons by user. The demo user has no saved lessons in this capture.*

</details>

## Security and Limitations

- Conductor is designed for one trusted local operator. Compose publishes ports on loopback. The application has no authentication or secure multi-user isolation. Keep the running service off the public internet even when sharing its source code.
- Sensitive actions require explicit approval of the exact arguments. Email delivery is simulated and writes a local outbox artifact.
- The credential-free showcase uses scripted model responses and fixture tools. Arbitrary live tasks require your own provider credentials. Keep credentials in the ignored `.env` file.
- Tool permissions, SSRF checks, and workspace restrictions are enforced by the backend. See the [security boundaries and local filesystem limitations](docs/README.md#security-and-limitations).

## Documentation and Repository Layout

- [Architecture](docs/architecture.md) and [technical specification](docs/SPEC.md) cover the backend in `conductor/` and the React app in `frontend/`.
- [Evaluation](docs/evaluation.md) connects the runners in `eval/`, fixed inputs in `datasets/`, and committed evidence in `reports/`.
- [Commands](docs/commands.md), [troubleshooting](docs/README.md#troubleshooting), and [offline tests and replay](tests/fixtures/ci-replay/README.md) cover setup and verification.
