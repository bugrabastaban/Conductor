# T13 packaging acceptance

Use Windows PowerShell 5.1 in the checkout with Docker Desktop running Linux containers, Compose 2.24.4 or later, GNU Make, uv and Node 20.19+ (verified with Node 22). Initial setup needs access to dependency and image registries. The scripted showcase requires no provider credentials.

Run each line separately and continue after it succeeds.

```powershell
make setup
make up
make demo
```

`make up` starts the regular three-service stack. Its defaults bind PostgreSQL to localhost:5432, the backend to localhost:8000 and the frontend to localhost:5173. For a clean checkout with occupied ports, set `POSTGRES_PORT`, `BACKEND_PORT` and `FRONTEND_PORT` in the shell before starting. The regular stack retains its usual provider configuration.

`make demo` starts the independent `conductor-showcase` Compose project, waits for health and submits one new task. It also works without the regular stack running. Its default browser port is 5174. To choose a different port for the demo, use this single line in place of `make demo`.

```powershell
$env:SHOWCASE_PORT='15174'; make demo
```

1. Open the task URL printed by the launcher. The terminal explicitly identifies FakeLLM and fixture mode. PostgreSQL, checkpoints, specialist execution, tool calls, Reviewer verdict calculation, the UI and the approval gate run through the normal application.
2. Open the **approval URL** printed in that same terminal. Check the task ID, recipient, subject and proposed body. The task waits here for your decision. The report should list annual totals of USD 810, 960 and 1,260.
3. For the approve path, select **Approve**, then **Confirm approve** in the browser. The terminal follows the existing task and prints the final status, warnings and result. Check for one resolved approval and one successful simulated delivery in the task trace. To inspect the isolated outbox from a second shell using the default project, run the following.

```powershell
docker compose -p conductor-showcase -f docker-compose.yml -f docker-compose.demo.yml exec -T backend ls -l /app/workspace/outbox
```

Each deliberate `make demo` invocation creates a new task. Startup loads its plan, scripted turns and fictional pages from the image. Restarting the services preserves task and approval history, the report and the outbox in project volumes. The demo disables memory and uses zero model tokens. Its traces demonstrate orchestration and authorization. Live model quality and provider cost require separate measurements.

Stop both projects while retaining their volumes:

```powershell
docker compose -p conductor-showcase -f docker-compose.yml -f docker-compose.demo.yml down
make down
```

## Owner acceptance

The owner confirmed that all GitHub Actions CI checks passed and that a fresh GitHub clone passed `make setup`, `make up` and `make demo`. The owner approved the action in the browser. Showcase task `8e47f5e0-9465-478b-8f6c-f3e8435cc71e` completed and returned the correct recommendation. T13 is accepted.

The offline CI check verifies all eight frozen task outcomes and the native task runner exit of 2. It also checks standalone Reviewer replay and comparable regression metrics. Live p95 cost and duration remain deferred to manual evaluations. The owner-approved T12-B partial provider comparison exception still applies. [Replay evidence](../tests/fixtures/ci-replay/README.md)
