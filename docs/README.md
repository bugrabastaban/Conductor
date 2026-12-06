# Conductor documentation

## Getting started

- [Quick Start](../README.md#quick-start) for the credential-free showcase and browser approval.
- [Commands and configuration](commands.md) for development, replay, and live-provider setup.
- [Environment template](../.env.example) and [provider budget](budget.md) for local credentials and live-run planning.

## Architecture

- [Detailed diagram and source map](architecture.md).
- [Technical specification](SPEC.md) for the API, workflow, approval rules, storage, UI, and evaluation contracts.

## Security and limitations

- **Network access.** The fetch tool blocks unsafe schemes and private, loopback, link-local, or metadata addresses. It validates DNS, pins public addresses for the connection, and revalidates redirects.
- **Workspace access.** The sandbox rejects traversal, absolute paths, and link escapes and limits file sizes. Use a local workspace under the service's control. Windows traversal uses directory handles that deny deletion while held and rejects reparse points. Linux uses directory-relative, no-follow operations and checks that pinned directories still match the requested path. An external process with workspace write access can still relocate directories in the final syscall window or change a verified draft before separate outbox publication. A synchronous filesystem stall can delay timeout handling.
- **Tools and untrusted data.** Specialists use tool allowlists. The executor validates arguments and applies call limits and timeouts. Fetched pages, tool output, and retrieved memories are treated as untrusted data.
- **Approval and email.** A trusted persisted approval binds to the exact invocation and effective arguments. Outbox writes are simulated. Use fictional recipients and keep outbox contents out of shared screenshots and reports. See [approval and PostgreSQL restart checks](t06-verification.md).
- **Privacy and resource controls.** Trace and log previews are bounded and mask recognized credentials and email addresses. Protect the local cache, workspace, and database. Task deadlines, retries, provider rate limits, and budget preflight limit resource use.
- **Local deployment.** Keep the service on loopback for one trusted operator. The application has no authentication. The caller supplies the user ID used to scope memory queries. [README summary](../README.md#security-and-limitations) · [Security specification](SPEC.md#14-security-and-privacy)

## Evaluation

- [Results, methodology, and provenance](evaluation.md) for the baseline, final held-out results, Supervisor comparison, Reviewer, memory, safety, and partial provider comparison.
- [Dataset freeze and run preflight](t11-verification.md#commands-and-budget), [offline failure analysis](t12-failure-analysis.md), and [regression checker](t12-gate-checker.md).
- [Frozen smoke and Reviewer replay](../tests/fixtures/ci-replay/README.md) for the offline CI contract.

## Troubleshooting

- **Stack health or port conflicts.** Run `docker compose ps` from the checkout. On Windows, run `curl.exe http://127.0.0.1:8000/health` to check the regular API. Set the appropriate [port override](commands.md#local-stack-and-shutdown) before launching.
- **Showcase awaiting approval.** Open the printed approval URL. Review the proposed action, then select **Approve** and **Confirm approve**. This flow was verified from a fresh GitHub clone in task `8e47f5e0-9465-478b-8f6c-f3e8435cc71e`. The scripted run uses no model tokens. To inspect the simulated outbox, run this from the repository root.

  ```powershell
  docker compose -p conductor-showcase -f docker-compose.yml -f docker-compose.demo.yml exec -T backend ls -l /app/workspace/outbox
  ```

- **API approval or report checks.** Submit a decision to `POST /approvals/{id}`. In Windows PowerShell 5.1, decode the raw HTTP response as UTF-8 before comparing its report text with the UTF-8 workspace file.
- **Replay cache miss.** Check the revision, dataset, provider, model, and prompt identities against the [replay provenance](../tests/fixtures/ci-replay/README.md). Replay fails closed on a miss.
