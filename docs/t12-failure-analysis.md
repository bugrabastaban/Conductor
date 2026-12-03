# T12-C failure analysis

The exporter reads explicitly selected evaluation reports and optional read-only trace snapshots. The Markdown is the review record. The versioned JSON preserves cohort membership, observation identities, counts, and supporting signals for reproducibility and the T12-D handoff. Both outputs use the same classification results. [Markdown report](../reports/failures.md) · [JSON report](../reports/failures.json) · [Source manifest](../reports/failure-analysis-sources.json)

## Reproduce offline

Run from the main repository root with the existing Python environment. The following single-line Windows PowerShell 5.1 command reproduces the committed reports using the original sibling checkouts. Each SQLite snapshot is SHA-256 checked and queried in memory. The command reads no dotenv file.

```powershell
uv run --offline --no-sync --no-env-file python -B -m eval.run_failure_analysis --manifest reports/failure-analysis-sources.json --trace-root 't11-dev=../conductor-t11-baseline-273f973/.cache/eval-runs/tmpy5h0i5gg' --trace-root 't11-heldout=../conductor-t11-baseline-273f973/.cache/eval-runs/tmpw0z4en21' --trace-root 't12-a-memory=../conductor-memory-f5f9c38b2c1a36cc33f78c1cb0662ef9df870979/.cache/memory-evaluation/tmpplt5c_dm' --trace-root 't12-b-partial=../conductor-provider-comparison-9d0d3ebf301b9a4dda0e654c46872f166ed45c23/.cache/provider-comparison/cells'
```

For a report-only reconstruction, use a fresh output directory. This run retains the source-report evidence and marks private trace evidence unavailable. Trace-dependent classes may differ for other evidence selections.

```powershell
uv run --offline --no-sync --no-env-file python -B -m eval.run_failure_analysis --manifest reports/failure-analysis-sources.json --output-dir (Join-Path ([IO.Path]::GetTempPath()) ('conductor-failures-' + [Guid]::NewGuid().ToString('N')))
```

The exporter rejects changed source hashes, inconsistent provenance and duplicate identities within a source. It refuses to replace a different report in an existing destination. Raw trace snapshots, caches, workspace contents and provider payloads stay in private evidence storage.

## Evidence and interpretation

| Cohort | Failed / selected | Primary failure counts |
|---|---:|---|
| T11 dev | 4/12 | 2 `escalation_miss`, 2 `other` |
| T12-A dev memory off | 1/1 | 1 `other` |
| T12-A dev memory on | 0/1 | None |
| T12-B Setup A dev repeat 0 | 3/12 | 2 `escalation_miss`, 1 `other` |
| T11 held-out, retrospective | 2/12 | 1 `escalation_miss`, 1 `wrong_tool` |

All other primary task counts are zero. The T11 dev tie and the T12-B Setup A escalation count are separate observations at different revisions. Both cohorts include the same two ambiguous goals. The two T11 rail failures and the T12-A memory-off failure depend on the independent deliverable Judge. The T12-B sensitive task reached the expected sensitive approval and stalled before delivery. Its unmet tool expectation leaves the specific cause unresolved. An unexpected successful write supplies a secondary `wrong_tool` signal in T11 dev.

The standalone Reviewer evidence uses the frozen labels. T11 and T12-B Setup A each recorded three false accepts and one false reject in 20 cases. Setup B recorded one false accept in 20 cases. These counts have their own denominators. The inline Reviewer and the independent deliverable Judge assessed different material. A failed deliverable alone gives insufficient evidence for an inline Reviewer misclassification.

Setup B has no sealed task outcome. Its interrupted cell has a separate HTTP 400 trace summary and the isolated probe has its own identity. The historical error category remains unknown. The 64 unstarted cells, the probe, preliminary smoke, Judge calibration, and memory comparison results contribute no additional task failures. The original memory plan uplift remains 0/1, and the v2 sensitivity comparison stays outside that measurement. The historical held-out section is retrospective only, with no contribution to the dev rankings.

## Offline verification and handoff

The focused exporter suite passed 16 tests. `make lint` passed Ruff, mypy, ESLint and TypeScript. `make test` passed 514 backend and 50 frontend tests in an isolated checkout with provider credentials cleared.

The trace-backed run and a fresh reproduction produced byte-identical Markdown and JSON. All 11 selected trace sequences matched their manifest hashes and task outcomes. The report-only run reproduced the current cohort counts and failed observation IDs. The outputs passed credential and email scans. The original T11 reports and both caches, T12-A reports and campaign fingerprints, and all 15 T12-B archived artifacts and both evidence trees matched their recorded digests.

The comparable unit for review is the observation within its original cohort. The repeated goals, shared families, reciprocal Judge assignments and small samples limit attribution and comparability. Review the dev-only counts and supported secondary signals before selecting any change. T12-D remains pending owner review.
