# T09 owner verification

T09 implements Tasks and the live Run View. Owner live acceptance is pending. Run the following commands from the repository root in Windows PowerShell 5.1.

## Start the application

Use the configured free-tier LLM credentials in the backend environment and fixture tools. The demo uses live LLM calls on cache misses and simulates email delivery after approval. Run one backend for the configured PostgreSQL database.

Install dependencies if needed.

```powershell
make setup
```

For local development, start PostgreSQL and then the backend in the same terminal.

```powershell
docker compose up -d --wait postgres
```

```powershell
$env:TOOLS_MODE='fixture'; $env:EVAL_MODE='live'; $env:CACHE_DIR=Join-Path $PWD ('.cache/t09-owner-' + [guid]::NewGuid().ToString('N')); Remove-Item Env:FAULT_INJECTION -ErrorAction SilentlyContinue; make run-backend
```

Start Vite in a second terminal. It proxies browser API requests to port 8000.

```powershell
make run-frontend
```

For the containerized app, use this command instead of the local backend and Vite startup. Set `TOOLS_MODE=fixture`, `EVAL_MODE=live` and the selected provider's credentials in the backend's ignored `.env` before starting Compose.

```powershell
make up
```

Check API connectivity through the frontend, then open Tasks.

```powershell
curl.exe --fail --silent --show-error http://127.0.0.1:5173/api/health
```

```powershell
Start-Process 'http://127.0.0.1:5173/tasks'
```

## Run the owner checks

1. On **Tasks**, check that the connection shows **Connected**. Open **New task**, choose **Cloud plan comparison**, and confirm the goal and **Use memory** setting before selecting **Create task** once.
2. Confirm that the browser opens the new run. Record the task ID from the URL. Watch for the validated plan, check that the edges match its dependencies, and observe node statuses and the Plan, Execute, Review, and Deliver stages. Watch the timeline without refreshing. A cached run can move too quickly to see every intermediate state.
3. Open a graph node or a related timeline entry. Inspect the tool name, input, output, and review verdict where recorded. Check that masking and truncation are visible where the backend supplies them. Open a node with Enter and use Escape to close the drawer. Focus should return to the trigger.
4. If the cloud demo pauses for email approval, verify that the run shows **Awaiting approval**. T09 displays the pause. The approval controls are scheduled for T10. To continue this task, use the existing [T07 approval procedure](t07-verification.md#owner-modify-and-reconnect-check) for the task ID from the UI. Begin with its helper definitions and use the existing UI task ID in place of its task submission step. Review the pending action before deciding. For an independent report-only check, submit **Rail pass recommendation**.
5. When a report is available, use **Copy** and **Download** and confirm that their text matches the published report. Reload the run URL and confirm that the graph and trace still appear. After a terminal run drains its events, **Disconnected** is expected on the Run View. Return to **Tasks** to check its separate global stream.
6. On both screens, switch between dark and light themes, reload to verify persistence, and check the layout at 1024 px and at your regular desktop width. Check visible focus, dialogs, status text, and the OS reduced-motion preference. A temporary connection loss should show **Reconnecting**, then **Connected** on recovery or **Disconnected** with a manual reconnect control after the retry budget is spent.
7. Record the task ID and any visual or usability issues in [the project log](log.md). Include the browser, viewport width, theme, expected and observed behavior, and reproduction steps.
