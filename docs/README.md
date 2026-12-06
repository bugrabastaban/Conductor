# Conductor documentation

## Getting started

Follow the [README quick start](../README.md#quick-start) to install dependencies, start Compose, and run the credential-free showcase. The showcase creates an approval request, prints its browser URL, and waits for a human decision.

## Architecture

- [System diagram and source entry points](../README.md#architecture)
- [Technical specification](SPEC.md) for the API, workflow, approval rules, storage, UI, and evaluation contracts

## Configuration

Start from the [environment template](../.env.example). Keep credentials in the ignored `.env` file. The [README provider setup](../README.md#replay-and-optional-real-provider-runs) describes replay, fixture tools, and live modes. See [provider quotas and budget](budget.md) before a live run.

## Security and limitations

- [Security summary](../README.md#security-and-limits) and [security specification](SPEC.md#14-security-and-privacy). The local service assumes one trusted operator and has no application authentication.
- **Filesystem boundary.** Use a local workspace under the service's control. Windows traversal uses directory handles that deny deletion while held and rejects reparse points. Linux uses directory-relative, no-follow operations and checks that pinned directories still match the requested path. An external process with workspace write access can still relocate directories in the final syscall window or change a verified draft before the separate outbox publication. A synchronous filesystem stall can delay timeout handling.
- **Email approval.** A trusted persisted approval binds to the exact invocation and effective arguments. Outbox writes are simulated. See [approval and PostgreSQL restart checks](t06-verification.md).

## Evaluation methodology

- [Dataset freeze, run commands, and budget preflight](t11-verification.md#commands-and-budget)
- [Regression gates, compatibility, and exit codes](t12-gate-checker.md)
- [Frozen smoke and Reviewer replay](../tests/fixtures/ci-replay/README.md). CI verifies replay outcomes and comparable metrics. Live-only p95 cost and duration require eligible live observations.
- [Offline failure analysis](t12-failure-analysis.md)

## Evaluation results and provenance

| Evidence | Source |
|---|---|
| Historical baseline and standalone Reviewer | [T11 source hashes, observed failures, and owner acceptance](t11-verification.md#final-t11-baseline-and-acceptance-verification) |
| Supervisor prompt comparison | [Paired results and adoption gates](../reports/supervisor-comparison/comparison.md) · [Controlled protocol](t12-supervisor-comparison.md) |
| Final held-out and paired memory measurements | [Final evidence package](../reports/t12-d-final/closure.md) · [Pinned settings and digests](t12-final-evaluation.md#frozen-identities) |
| Earlier memory evidence and separate Judge sensitivity check | [Original results, request reconstruction, and format provenance](t12-memory-verification.md) |
| Partial provider comparison | [Source observations and owner-approved exception](../reports/provider-comparison-partial/README.md) · [Campaign procedure](t12-provider-comparison.md) |

The owner accepted the memory infrastructure with a behavioral exception. In the second manual task, the Supervisor received the retrieved lessons from the first task. Its plan and report omitted the intended break-even analysis. The first report also made some unsupported or mathematically inconsistent claims that the Reviewer accepted. The original visible-reuse criterion remained unmet. The controlled memory measurements are indicative. The partial provider campaign leaves provider ranking and three-repeat consistency undefined.

## Troubleshooting

- **Stack health or port conflicts.** Run `docker compose ps` from the checkout. On Windows, use `curl.exe http://127.0.0.1:8000/health` to check the regular API. The defaults are 5432 for PostgreSQL, 8000 for the API, 5173 for the regular UI, and 5174 for the showcase. Set the matching override from the [quick start](../README.md#quick-start) before launching.
- **Showcase awaiting approval.** Open the printed approval URL and review the proposed action. Select **Approve**, then **Confirm approve**. The owner verified this flow from a fresh GitHub clone in task `8e47f5e0-9465-478b-8f6c-f3e8435cc71e`. The scripted run uses no model tokens. To inspect its simulated outbox locally, run this from the repository root.

  ```powershell
  docker compose -p conductor-showcase -f docker-compose.yml -f docker-compose.demo.yml exec -T backend ls -l /app/workspace/outbox
  ```

- **API approval or report checks.** Submit a decision to `POST /approvals/{id}`. In Windows PowerShell 5.1, decode the raw HTTP response as UTF-8 before comparing its report text with the UTF-8 workspace file.
- **Replay cache miss.** Check the revision, dataset, provider, model, and prompt identities against the [replay provenance](../tests/fixtures/ci-replay/README.md). Replay fails closed on a miss.
