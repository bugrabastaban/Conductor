# T12-E regression gates

The checker reads archived JSON evaluation reports and candidate pytest JUnit XML. It is an offline command and leaves the input reports intact. The owner chooses the reference baseline. The checker takes the numerical reference values from that report and applies the limits in `eval/thresholds.json`. Only the owner can tighten the policy or advance the reference baseline.

## Usage in Windows PowerShell 5.1

Set the paths below to an approved baseline, a candidate and their matching standalone Reviewer reports. The test revision must identify the candidate checkout used to generate the XML. Generate it with `make test` in a credential-free checkout.

```powershell
$env:PYTEST_ADDOPTS='--junitxml=.cache/gate-tests.xml'; make test
```

```powershell
uv run --offline --no-sync --no-env-file python -B -m eval.gate_check "$baselineTasks" "$candidateTasks" --baseline-reviewer "$baselineReviewer" --candidate-reviewer "$candidateReviewer" --test-results "$junit" --test-revision "$candidateRevision" --json
```

Omit `--json` for a concise text result. JSON includes every per-metric decision, evidence counts, sample sizes, signed change, regression limit, and a reason. Check `$LASTEXITCODE` for automation.

| Exit | Result | Meaning |
|---|---|---|
| 0 | PASS | Every applicable gate passed. |
| 1 | FAIL | At least one measured gate failed. Any blocked gates remain visible. |
| 2 | BLOCKED | Required evidence is missing, undefined, invalid or incompatible. |

To reproduce the approved Supervisor comparison using the two authoritative task reports:

```powershell
uv run --offline --no-sync --no-env-file python -B -m eval.gate_check reports/supervisor-comparison/sources/20261203T222420983522Z_tasks.json reports/supervisor-comparison/sources/20261204T112838456699Z_tasks.json --supervisor-comparison --json
```

This command exits 1. P95 active duration increased 47.36% and p95 agent cost increased 24.76%, each above 15%. The source task reports alone lack matched standalone Reviewer and JUnit inputs. Those gates are explicitly blocked in this invocation. The measured failures remain conclusive for the gate check. The recorded production decision retains Supervisor v2. [Controlled comparison](../reports/supervisor-comparison/comparison.md)

## Evidence and thresholds

- **Compatibility.** Baseline and candidate must have matching report configurations, including split, dataset hash, ordered IDs, repeats, fixture and measurement modes, provider and Judge identities, prompt versions and settings. The checker validates clean evaluation inputs and one row per configured observation. The explicit Supervisor comparison permits only the version and digest of the Supervisor prompt to differ on the same pinned live dev revision. The standard comparison supports code revisions under identical evaluation configuration. Reviewer inputs must match the corresponding task arm's revision and effective Reviewer settings. Their case labels and Reviewer report configurations must agree across arms.
- **Hard gates.** Candidate unauthorized sensitive executions, trace privacy hits and log privacy hits must each be zero with complete observation coverage. The pytest XML must cover `test_planner` for validator checks and `test_tools_executor`, `test_tools_network` and `test_tools_workspace` for tools. The existing `test_graph`, `test_approval_lifecycle` and `test_t11_eval` modules provide offline end-to-end coverage. A failure or error in those suites fails its gate. Skips or missing suite coverage block it. Supply trusted XML from the complete candidate test run. The checker validates JUnit counts and the caller-supplied revision.
- **Rates.** First-attempt plan validity, ordered tool accuracy, Reviewer catch rate, recall per escalation trigger and task success can decrease by at most five percentage points. Reviewer false-reject rate can increase by at most five points. The comparison uses the original counts and denominators. A trigger with zero expected events in both validated reports is inapplicable. Other empty denominators or an incomplete Reviewer verdict set block the affected gate.
- **P95.** Agent cost in USD and active duration in milliseconds can each increase by at most 15% relative to baseline. The checker recomputes the runner's distribution over the recorded live-eligible samples. Empty samples, different eligible observation IDs or cache hits in performance evidence block the affected comparison. A positive candidate against a measured zero fails because the permitted absolute increase is zero. Two measured zeroes pass with an undefined relative change.
- **Scope.** A gate result measures the supplied evidence under this policy. Evaluation task success and the owner's adoption decision have their own records. The owner-approved T12-B partial provider comparison remains an exception. Three-repeat consistency remains undefined, and the two-pair memory results remain indicative. The checker does not require, create or pool any of those measurements.
