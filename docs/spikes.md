# T00 spike results

## Manual setup

Run `make setup` at the repository root. Create free-tier keys using the provider
dashboards, then fill in the existing `.env` using the names in `.env.example`.
Check model availability and account limits in your provider dashboards before
rerunning a live spike. [T00 call budget](budget.md)

| Variable | What to enter |
| --- | --- |
| `GEMINI_API_KEY` | [Google AI Studio API key](https://aistudio.google.com/api-keys) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| `GEMINI_EMBEDDING_MODEL` | A free-tier Gemini text embedding model for rerunning s6. [Gemini embeddings](https://aistudio.google.com/docs/embeddings) |
| `GROQ_API_KEY` | [GroqCloud API key](https://console.groq.com/keys) |
| `GROQ_MODEL` | `openai/gpt-oss-120b` |
| `TAVILY_API_KEY` | [Tavily dashboard API key](https://app.tavily.com/) |
| `SPIKE_POSTGRES_DSN` | Connection URL for the disposable Postgres database below. |

## Commands and observations

Results are from the manual T00 runs. The commands reproduce each spike.

| Spike | Command from repository root | Result | Decision |
| --- | --- | --- | --- |
| s1 Gemini structured output | `uv run --no-sync --env-file .env python -m spikes.s1_gemini_structured` | **PASS.** `gemini-3.5-flash-lite` took 2.445 s and reported 18 prompt tokens, 28 output tokens, and 46 total tokens. | Main LLM |
| s2 Groq structured output | `uv run --no-sync --env-file .env python -m spikes.s2_groq_structured` | **PASS.** `openai/gpt-oss-120b` took 1.243 s and reported 210 prompt tokens, 156 completion tokens, and 366 total tokens. | Second LLM |
| s3 Tavily search | `uv run --no-sync --env-file .env python -m spikes.s3_tavily_search` | **PASS.** 3 relevant results in 1.692 s. | Tavily basic search |
| s4 LangGraph PostgreSQL checkpoint | [Pause and resume sequence](#s4-postgres-restart) | **PASS for cross-process resume.** Thread `t00-restart-1` paused in PID `17108` (2.876 s) and resumed in PID `9860` (0.042 s) with `approved=true`. | Forced termination was not independently confirmed. |
| s5 LangGraph fan-out | `uv run --no-sync --no-env-file python -m spikes.s5_langgraph_parallel` | **PASS.** `peak_active=2`, `joined=[1,2,3]`, elapsed 0.417 s. | Use `Send` for bounded fan-out. |
| s6 Gemini embeddings | `uv run --no-sync --env-file .env python -m spikes.s6_embeddings --option gemini` | **PASS.** 3072 dimensions in 2.713 s. Related cosine 0.8419, unrelated cosine 0.5867. | Comparison candidate |
| s6 Local MiniLM embeddings | `uv run --no-sync --no-env-file python -m spikes.s6_embeddings --option local` | **PASS.** 384 dimensions. First run 13.790 s including model download, second run 0.711 s. Related cosine 0.6592, unrelated cosine 0.1002. | Select local `all-MiniLM-L6-v2`. |
| s7 Quota probe | [Optional live command](#s7-quotas) | Dashboard limits recorded. The live quota probe was skipped. | Use dashboard values for T00 planning. |

### s4 Postgres restart

Start Docker and use a dedicated local database. In PowerShell, replace the
placeholder with a temporary URL-safe password and run the commands below. In
Bash, use `export POSTGRES_PASSWORD='<local-password>'` for the first line.

```powershell
$env:POSTGRES_PASSWORD = '<local-password>'
docker run --rm -d --name conductor-t00-postgres -p 127.0.0.1:55432:5432 -e POSTGRES_PASSWORD -e POSTGRES_DB=conductor_t00 postgres:16-alpine
docker exec conductor-t00-postgres pg_isready -U postgres -d conductor_t00
```

When it is ready, set `SPIKE_POSTGRES_DSN` in `.env` to
`postgresql://postgres:<local-password>@127.0.0.1:55432/conductor_t00?connect_timeout=5`.
Run the pause command using a fresh thread ID for each attempt.

```powershell
uv run --no-sync --env-file .env python -m spikes.s4_langgraph_interrupt pause --thread-id t00-restart-1
```

Wait for the flushed JSON with `status` set to `paused`. Terminate the Python
process from another terminal with `Stop-Process -Id <pid>` in PowerShell or
`kill -KILL <pid>` on Linux/macOS, using the `pid` from the spike's output. Keep
Postgres running. In the second terminal, resume the same thread.

```powershell
uv run --no-sync --env-file .env python -m spikes.s4_langgraph_interrupt resume --thread-id t00-restart-1
```

Expect `status: resumed`, `approved: true` and a fresh process. Run
`docker stop conductor-t00-postgres` after recording the result. The dedicated
container and its checkpoint data are disposable. [Postgres image](https://hub.docker.com/_/postgres) [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) [PostgresSaver reference](https://reference.langchain.com/python/langgraph.checkpoint.postgres/PostgresSaver)

### s7 Quotas

These are the original T00 observations. For T11 planning use the November 29 account check, which supersedes Gemini's earlier TPM observation and records Groq's daily token ceiling. [Current quotas and enforcement](budget.md#account-limits-and-enforcement)

| Provider, model, or plan | Dashboard RPM | Dashboard RPD | Dashboard TPM | Dashboard credits | Source |
| --- | --- | --- | --- | --- | --- |
| Gemini `gemini-3.5-flash-lite` | 15 | 500 | 30,000 | — | User observation. [AI Studio rate limits](https://aistudio.google.com/rate-limit) |
| Groq `openai/gpt-oss-120b` | 30 | 1,000 | 8,000 | — | User observation. The values match the published Free Plan model row, checked 2026-11-23. [GroqCloud limits](https://console.groq.com/settings/limits) [Groq rate limits](https://console.groq.com/docs/rate-limits) |
| Tavily Researcher Free, basic search | Unreported | Unreported | — | 100 credits, reset period unreported | User observation. [Tavily dashboard](https://app.tavily.com/) |

If you later choose to sample on a free-tier account with at least six requests
available, explicitly opt in for one provider at a time. Replace `RPM_CAP` with
an integer at or below the account's documented RPM. Use `gemini`, `groq` or
`tavily` for `--provider`.

```text
uv run --no-sync --env-file .env python -m spikes.s7_quota_probe --live --provider gemini --max-rpm RPM_CAP
```

The probe sends up to six requests per provider, two each at one-quarter,
one-half and the full cap. It stops the invocation on the first HTTP 429 and
prints any rate-limit headers. Its highest accepted sample RPM describes the
spacing of a successful pair of requests. Use the dashboard for sustained and
daily limits.

## Provider decisions

| Role | User selection | T00 evidence |
| --- | --- | --- |
| Main LLM | `gemini-3.5-flash-lite` | s1 structured output and token usage |
| Second LLM | `openai/gpt-oss-120b` | s2 structured output and token usage |
| Embeddings | Local `all-MiniLM-L6-v2` | s6 ranked the related pair higher and ran locally after the initial model download |
