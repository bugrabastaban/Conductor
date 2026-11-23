# T00 spike results

## Manual setup

Run `make setup` at the repository root. Create free-tier keys using the provider
dashboards, then fill in the existing `.env` using the names in `.env.example`.
Use the dashboard to confirm model availability and record the account limits in
the quota table below and in [budget.md](budget.md).

| Variable | What to enter |
| --- | --- |
| `GEMINI_API_KEY` | [Google AI Studio API key](https://aistudio.google.com/api-keys) |
| `GEMINI_MODEL` | A free-tier Flash or Flash-Lite model with structured output. One candidate is [`gemini-3.1-flash-lite`](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite). |
| `GEMINI_EMBEDDING_MODEL` | A free-tier text embedding model such as [`gemini-embedding-001`](https://aistudio.google.com/docs/embeddings). |
| `GROQ_API_KEY` | [GroqCloud API key](https://console.groq.com/keys) |
| `GROQ_MODEL` | A model that supports strict JSON schema on your free tier. One candidate is [`openai/gpt-oss-20b`](https://console.groq.com/docs/structured-outputs). |
| `TAVILY_API_KEY` | [Tavily dashboard API key](https://app.tavily.com/) |
| `SPIKE_POSTGRES_DSN` | Connection URL for the disposable Postgres database below. |

## Commands and observations

| Spike | Command from repository root | Result | Decision |
| --- | --- | --- | --- |
| s1 Gemini structured output | `uv run --no-sync --env-file .env python -m spikes.s1_gemini_structured` | Pending. Record model, latency, parsed fields and token usage. | Pending |
| s2 Groq structured output | `uv run --no-sync --env-file .env python -m spikes.s2_groq_structured` | Pending. Record model, latency, parsed fields and token usage. | Pending |
| s3 Tavily search | `uv run --no-sync --env-file .env python -m spikes.s3_tavily_search` | Pending. Record result count, relevance and latency. | Pending |
| s4 LangGraph restart | Run the pause, terminate and resume sequence below. | Pending. Record both PIDs, the thread ID, the interrupt and the resumed result. | Pending |
| s5 LangGraph fan-out | `uv run --no-sync --no-env-file python -m spikes.s5_langgraph_parallel` | Pending. Expect `peak_active: 2` and `joined: [1, 2, 3]`. Record elapsed time and branch events. | Pending |
| s6 Embeddings | `uv run --no-sync --env-file .env python -m spikes.s6_embeddings` | Pending. Record both models' dimensions, elapsed time and related/unrelated cosine scores. | Pending |
| s7 Quota probe | Optional live command below. Consult the dashboards for quotas. | Pending dashboard observations. | Pending |

The first local embedding run may download Chroma's all-MiniLM-L6-v2 model. Use
`--option local` to rerun the local candidate alone and record cold and warm timing
separately. Both candidates should rank the two sentences about a cat above the
cat and train pair. [Chroma embedding documentation](https://docs.trychroma.com/docs/embeddings/embedding-functions)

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

Record limits from your provider dashboards. If you later choose to sample on a
free-tier account with at least six requests available, explicitly opt in for
one provider at a time. Replace `RPM_CAP` with an integer at or below the
account's documented RPM. Use `gemini`, `groq` or `tavily` for `--provider`.

```text
uv run --no-sync --env-file .env python -m spikes.s7_quota_probe --live --provider gemini --max-rpm RPM_CAP
```

The probe sends up to six requests per provider, two each at one-quarter,
one-half and the full cap. It stops the invocation on the first HTTP 429 and
prints any rate-limit headers. Its highest accepted sample RPM describes the
spacing of a successful pair of requests. Use the dashboard for sustained and
daily limits.

| Provider | Model/API and free-tier plan | Console RPM | Console daily or monthly limits | Source and date checked |
| --- | --- | --- | --- | --- |
| Gemini | Pending | Pending | Pending | [AI Studio rate limits](https://aistudio.google.com/rate-limit) |
| Groq | Pending | Pending | Pending | [GroqCloud limits](https://console.groq.com/settings/limits) |
| Tavily | Basic search, plan pending | Pending | Pending | [Tavily dashboard](https://app.tavily.com/) |

## Provider decisions

| Role | Human choice | Why |
| --- | --- | --- |
| Main LLM | Pending | |
| Second LLM | Pending | |
| Embeddings | Pending | |
