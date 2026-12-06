# Architecture

The React UI submits goals and approval decisions through FastAPI and follows run progress over SSE. LangGraph coordinates planning, execution, review, and pause/resume. PostgreSQL stores tasks, approvals, traces, and checkpoints. ChromaDB stores retrieved lessons separately.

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

## Execution and data boundaries

- The Supervisor produces a structured dependency graph. Code validates the plan and its tool declarations before scheduling dependency-ready steps.
- Specialists call tools through the guarded executor. The Reviewer checks grounding, completeness, format, and consistency. A rejected result can return for another attempt within the configured limit.
- A sensitive tool signals the graph to pause. The recorded decision binds to the invocation and its effective arguments. The graph can resume a pending approval after restart.
- The shared call layer applies rate limits, retries, and replay to the model providers and live search. The memory service retrieves relevant lessons before planning and uses local MiniLM embeddings.
- Evaluation runners exercise the same workflow, use separate judgments where applicable, and produce reports for the regression checker. See the [evaluation guide](evaluation.md).

## Source map

[Workflow](../conductor/graph/workflow.py) · [Backend entry point](../conductor/api/main.py) · [Evaluation runners](../eval/) · [Technical specification](SPEC.md)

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
