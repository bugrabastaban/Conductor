# T03 verification

Run `make lint` and `make test` from the repository root. The planner tests use
scripted `FakeLLM` responses. CLI tests seed the shared cache from a fake provider
and verify replay with the provider factory disabled.

## Manual planning checks

Use the configured free-tier provider and its key in the ignored `.env` file.
Select live mode for this shell with `export EVAL_MODE=live` on POSIX or
`$env:EVAL_MODE = 'live'` in PowerShell. Run the four commands below. Briefly
review each plan's dependency order, specialist assignments, and final writer
step. The CLI prints the validation result, prompt version, and attempt count
along with each valid plan.

```sh
make run-cli ARGS="plan 'Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com.'"
make run-cli ARGS="plan 'Summarize the library reading group options and recommend one for a group of ten.'"
make run-cli ARGS="plan 'Compare single tickets and monthly rail passes for 24 rides and explain the cheapest option.'"
make run-cli ARGS="plan 'Draft a two-section project brief. Develop the risks section first and merge it with the timeline in the final brief.'"
```

For the demo plan, check that the email work belongs to a writer and declares
`tool:send_email`. The command only generates a plan. In PowerShell, use the
same `make` syntax or call `uv run --no-sync python -m conductor.cli plan
"Your goal here"` directly. In replay mode, an absent cache entry exits with
`replay_cache_miss`.

## Tool declarations

The public plan schema is unchanged. A `tool:<name>` string in a subtask's
`inputs` declares a tool for planning. Validation checks the name and the
specialist against the metadata used by T02 registration. A declaration neither
authorizes a call nor triggers one. The executor retains control over allow-lists,
sensitive approvals, and runtime checks.

The validator checks explicit declarations. It cannot reliably infer undeclared
tool needs from arbitrary descriptions. The supervisor prompt asks the model to
declare tools when needed, including `tool:send_email` for email-related work.
