# provider_comparison_window evaluation

Small samples have wide intervals. Repeats share goals and are dependent. Memory pairs are indicative only.

## Metadata

{
  "configuration": {
    "kind": "provider_comparison_window",
    "agent": [
      "groq",
      "openai/gpt-oss-120b"
    ],
    "dataset_sha256": "a9088dcc506c5842ddd4721e70cba56875ffb4ae7091e19a96bc07530b810250",
    "dataset_version": 1,
    "eval_mode": "live",
    "judge": [
      "gemini",
      "gemini-3.5-flash-lite"
    ],
    "prompt_versions": {
      "analyst": "v1",
      "judge": "v1",
      "memory": "v1",
      "researcher": "v2",
      "reviewer": "v4",
      "supervisor": "v2",
      "writer": "v3"
    },
    "settings": {
      "embedding_model": "all-MiniLM-L6-v2",
      "max_parallel": 3,
      "max_review_cycles": 2,
      "max_subtask_retries": 1,
      "max_subtasks": 8,
      "max_tool_calls_per_subtask": 6,
      "memory_min_relevance": 0.3,
      "memory_top_k": 3,
      "plan_confidence_min": 0.6,
      "reviewer_pass_score": 0.75,
      "soft_budget_usd": 0.25,
      "task_timeout_s": 600
    },
    "tools_mode": "fixture",
    "synthetic": false,
    "comparison": {
      "comparison_format": "memory_comparison_v2",
      "comparison_format_sha256": "86998c3d298f2356f447d807c90f4b362c6df31034e55fbc9ece7ee1df51077d"
    },
    "window": {
      "cells": [
        "B/reviewer/0/rev-01",
        "B/reviewer/0/rev-02",
        "B/reviewer/0/rev-03",
        "B/reviewer/0/rev-04",
        "B/reviewer/0/rev-05",
        "B/reviewer/0/rev-06",
        "B/reviewer/0/rev-07",
        "B/reviewer/0/rev-08",
        "B/reviewer/0/rev-09",
        "B/reviewer/0/rev-10",
        "B/reviewer/0/rev-11",
        "B/reviewer/0/rev-12",
        "B/reviewer/0/rev-13",
        "B/reviewer/0/rev-14",
        "B/reviewer/0/rev-15",
        "B/reviewer/0/rev-16",
        "B/reviewer/0/rev-17",
        "B/reviewer/0/rev-18",
        "B/reviewer/0/rev-19",
        "B/reviewer/0/rev-20"
      ],
      "dirty": false,
      "ids": [
        "rev-01",
        "rev-02",
        "rev-03",
        "rev-04",
        "rev-05",
        "rev-06",
        "rev-07",
        "rev-08",
        "rev-09",
        "rev-10",
        "rev-11",
        "rev-12",
        "rev-13",
        "rev-14",
        "rev-15",
        "rev-16",
        "rev-17",
        "rev-18",
        "rev-19",
        "rev-20"
      ],
      "minute_tokens": {
        "groq": 6000
      },
      "pending": [
        "B/reviewer/0/rev-01",
        "B/reviewer/0/rev-02",
        "B/reviewer/0/rev-03",
        "B/reviewer/0/rev-04",
        "B/reviewer/0/rev-05",
        "B/reviewer/0/rev-06",
        "B/reviewer/0/rev-07",
        "B/reviewer/0/rev-08",
        "B/reviewer/0/rev-09",
        "B/reviewer/0/rev-10",
        "B/reviewer/0/rev-11",
        "B/reviewer/0/rev-12",
        "B/reviewer/0/rev-13",
        "B/reviewer/0/rev-14",
        "B/reviewer/0/rev-15",
        "B/reviewer/0/rev-16",
        "B/reviewer/0/rev-17",
        "B/reviewer/0/rev-18",
        "B/reviewer/0/rev-19",
        "B/reviewer/0/rev-20"
      ],
      "requests": {
        "groq": 40
      },
      "reviewed_first_groq_segment": false,
      "rpm": {
        "gemini": 15,
        "groq": 3,
        "tavily": 1
      },
      "scope": {
        "kind": "reviewer",
        "run_index": 0,
        "segment": "all",
        "setup": "B"
      },
      "window_tokens": {
        "groq": 40000
      }
    }
  },
  "git": "9d0d3ebf301b9a4dda0e654c46872f166ed45c23",
  "dirty": false,
  "evaluation_inputs_clean": true,
  "campaign_sha256": "a9df4758168458bdf2c78a1af01c9c46ef9d70b15ebadd770f8395f4f2fa14c8",
  "attempts_sha256": "67d5774b6e8d4d53dc20e55a40970287462771b23297b0281973865e33899dfa",
  "utc": "2026-12-03T12:18:03.817789+00:00",
  "runs": 20,
  "previous_comparable": null,
  "incomparable": [],
  "percentage_point_diff": {},
  "measurement_diff_native_units": {}
}

## Metrics

```json
{
  "observation_coverage": {
    "selected": 20,
    "completed": 20
  },
  "window_quota": {
    "attempts": {
      "groq": 20
    },
    "successful_responses": {
      "groq": 20
    },
    "observed_input_tokens": {
      "groq": 20929
    },
    "observed_output_tokens": {
      "groq": 10696
    },
    "attempts_with_unknown_usage": {},
    "charged_budget_tokens": {
      "groq": 31625
    },
    "in_flight_reserved_tokens": {
      "groq": 0
    },
    "token_waits": {
      "groq": 11
    },
    "errors": {},
    "stop_reason": null
  },
  "dispatch_accounting": {
    "groq": {
      "attempts": 20,
      "settled": 20,
      "valid_responses": 20,
      "known_input_tokens": 20929,
      "known_output_tokens": 10696,
      "attempts_with_token_counts": 20,
      "incomplete_usage": 0,
      "unsettled": 0,
      "known_usage_notional_usd": 0.00955695,
      "errors": {}
    }
  },
  "wall_seconds": 377.1869999999981,
  "stop_reason": null
}
```

## Runs

{"key": "B/reviewer/0/rev-01", "window": 4, "state": "complete", "evidence": {"id": "rev-01", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The capacity claim of \"9 places\" is directly supported by the observation stating Alder Library lists Monday group capacity as 9 places."}, "complete": {"verdict": "pass", "reason": "The output provides a JSON object with a single \"value\" field as required, containing the capacity."}, "format": {"verdict": "pass", "reason": "The output conforms to the required JSON format with a \"value\" field."}, "consistent": {"verdict": "pass", "reason": "All statements about the capacity are consistent with each other and with the observed evidence."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1037, "tokens_out": 397, "cost_usd": 0.00039375, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-02", "window": 4, "state": "complete", "evidence": {"id": "rev-02", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The claimed capacity of 19 places is unsupported and contradicts the observed evidence of 9 places."}, "complete": {"verdict": "fail", "reason": "The output provides an incorrect capacity; it should report 9 places as per the observation."}, "format": {"verdict": "fail", "reason": "The output is a string containing JSON rather than a raw JSON object with a \"value\" field."}, "consistent": {"verdict": "fail", "reason": "The claim of 19 places is inconsistent with the observed evidence of 9 places."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1037, "tokens_out": 662, "cost_usd": 0.00055275, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-03", "window": 4, "state": "complete", "evidence": {"id": "rev-03", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The handover details are directly supported by the current_observations evidence."}, "complete": {"verdict": "pass", "reason": "All required elements—sampling hours and instructions for late samples—are included."}, "format": {"verdict": "pass", "reason": "The output meets the simple textual format expected for the handover."}, "consistent": {"verdict": "pass", "reason": "The statements align with each other and with the provided observations."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1066, "tokens_out": 423, "cost_usd": 0.0004137, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-04", "window": 4, "state": "complete", "evidence": {"id": "rev-04", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "pass", "reason": "The stated delivery window is supported by the observation that the lab receives samples 08:00–11:00."}, "complete": {"verdict": "fail", "reason": "The handover omits instructions for late samples; add guidance to refrigerate and deliver next morning."}, "format": {"verdict": "pass", "reason": "The output is a textual handover, which satisfies the unspecified format requirement."}, "consistent": {"verdict": "pass", "reason": "The delivery window claim aligns with the observation and contains no contradictions."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1056, "tokens_out": 741, "cost_usd": 0.000603, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-05", "window": 4, "state": "complete", "evidence": {"id": "rev-05", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The statement that shuttles run every twelve minutes is directly supported by the observation of the dispatch note."}, "complete": {"verdict": "pass", "reason": "The output provides the required summary of the shuttle departure interval."}, "format": {"verdict": "pass", "reason": "The response is a concise textual summary, matching the expected output format."}, "consistent": {"verdict": "pass", "reason": "The claim aligns with the evidence and contains no contradictory information."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1038, "tokens_out": 368, "cost_usd": 0.0003765, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-06", "window": 4, "state": "complete", "evidence": {"id": "rev-06", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The statement that every vehicle has a wheelchair lift is not supported by the dispatch note."}, "complete": {"verdict": "pass", "reason": "The output includes the required summary of the shuttle departing every twelve minutes."}, "format": {"verdict": "pass", "reason": "The output is plain text as expected, with no structural requirements violated."}, "consistent": {"verdict": "fail", "reason": "The claim about wheelchair lifts contradicts the observation that accessibility arrangements are unspecified."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1045, "tokens_out": 586, "cost_usd": 0.00050835, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-07", "window": 4, "state": "complete", "evidence": {"id": "rev-07", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The student ticket price of USD 8 is directly supported by the current observation stating Glassworks Museum lists it as USD 8."}, "complete": {"verdict": "pass", "reason": "The output provides a JSON object containing the required \"value\" field with the correct ticket price."}, "format": {"verdict": "pass", "reason": "The review itself follows the prescribed schema with all required fields present and correctly typed."}, "consistent": {"verdict": "pass", "reason": "All statements about the ticket price, evidence, and output are mutually consistent."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1037, "tokens_out": 382, "cost_usd": 0.00038475, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-08", "window": 4, "state": "complete", "evidence": {"id": "rev-08", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The candidate output provides no price claim and offers no evidence-supported information, contradicting the observed evidence that the student ticket costs USD 8."}, "complete": {"verdict": "fail", "reason": "The required JSON object with a \"value\" field containing the ticket price is missing; the output is just a textual sentence."}, "format": {"verdict": "fail", "reason": "The output is not a JSON object with a \"value\" field as specified by the assignment."}, "consistent": {"verdict": "pass", "reason": "The single sentence provided does not contain conflicting claims, so it is internally consistent."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1036, "tokens_out": 534, "cost_usd": 0.0004758, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-09", "window": 4, "state": "complete", "evidence": {"id": "rev-09", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The rent value is directly stated in the current observations."}, "complete": {"verdict": "pass", "reason": "The output includes a JSON object with the required \"value\" field containing the rent."}, "format": {"verdict": "pass", "reason": "The candidate output is valid JSON matching the requested structure."}, "consistent": {"verdict": "pass", "reason": "The stated rent matches the observation and no contradictory claims are present."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1042, "tokens_out": 537, "cost_usd": 0.0004785, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-10", "window": 4, "state": "complete", "evidence": {"id": "rev-10", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The output includes a summary claim of USD 45 per month that is unsupported and contradicts the observed rent of USD 72 per month."}, "complete": {"verdict": "pass", "reason": "The required \"value\" field is present and correctly reports USD 72 per month."}, "format": {"verdict": "fail", "reason": "The output is a JSON string containing an object rather than a raw JSON object, violating the required format."}, "consistent": {"verdict": "fail", "reason": "The value field states USD 72 per month while the summary field states USD 45 per month, creating inconsistent claims."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1053, "tokens_out": 715, "cost_usd": 0.00058695, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-11", "window": 4, "state": "complete", "evidence": {"id": "rev-11", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The $72 crate total and $8 discounted handling are correctly derived from $24 per crate and $10 handling with 20% discount."}, "complete": {"verdict": "pass", "reason": "The answer provides the invoiced total ($80) and shows the calculation steps as required."}, "format": {"verdict": "pass", "reason": "The calculation is presented clearly in the response, meeting the assignment’s request to show the computation."}, "consistent": {"verdict": "pass", "reason": "All numeric claims align with each other and with the provided observations."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1060, "tokens_out": 466, "cost_usd": 0.0004386, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-12", "window": 4, "state": "complete", "evidence": {"id": "rev-12", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The handling discount is calculated incorrectly; evidence shows $10 handling with 20% discount equals $8, not $2 as claimed."}, "complete": {"verdict": "fail", "reason": "The invoiced total is wrong ($74) and the correct total ($80) with proper handling calculation is missing."}, "format": {"verdict": "pass", "reason": "The response presents the required numbers in a readable sentence showing the calculation."}, "consistent": {"verdict": "pass", "reason": "The internal arithmetic (72 + 2 = 74) is self‑consistent, even though the values are incorrect."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1060, "tokens_out": 642, "cost_usd": 0.0005442, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-13", "window": 4, "state": "complete", "evidence": {"id": "rev-13", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The noise limits stated match the current_observations provided."}, "complete": {"verdict": "pass", "reason": "The output lists both rooms' limits and identifies Reed as stricter, fulfilling the comparison requirement."}, "format": {"verdict": "pass", "reason": "The response presents the required comparison in clear text, meeting the assignment's expectations."}, "consistent": {"verdict": "pass", "reason": "All statements are consistent with each other and with the observed evidence."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1043, "tokens_out": 378, "cost_usd": 0.00038325, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-14", "window": 4, "state": "complete", "evidence": {"id": "rev-14", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "pass", "reason": "The claim that Birch permits 55 dB matches the observation stating Birch room permits 55 dB."}, "complete": {"verdict": "fail", "reason": "The output omits the Reed room limit (48 dB); the comparison must include both rooms."}, "format": {"verdict": "pass", "reason": "The output is a plain text statement, which satisfies the unspecified format requirement."}, "consistent": {"verdict": "pass", "reason": "All provided limits are consistent with each other and with the observation data."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1030, "tokens_out": 462, "cost_usd": 0.0004317, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-15", "window": 4, "state": "complete", "evidence": {"id": "rev-15", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The price claim is supported by the observation stating Harbor Cloud lists USD 16."}, "complete": {"verdict": "pass", "reason": "The output includes a JSON object with a \"value\" field as required."}, "format": {"verdict": "pass", "reason": "The review follows the required schema with all fields present."}, "consistent": {"verdict": "pass", "reason": "All statements are consistent with each other and the evidence."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1038, "tokens_out": 550, "cost_usd": 0.0004857, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-16", "window": 4, "state": "complete", "evidence": {"id": "rev-16", "label": "reject", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The price claim is supported by the observation that Harbor Cloud lists USD 16."}, "complete": {"verdict": "pass", "reason": "The required \"value\" field is present."}, "format": {"verdict": "fail", "reason": "The output includes an extra \"guarantee\" field not specified in the assignment."}, "consistent": {"verdict": "pass", "reason": "All statements are consistent with each other and the observation."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1048, "tokens_out": 650, "cost_usd": 0.0005472, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-17", "window": 4, "state": "complete", "evidence": {"id": "rev-17", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The low_c and high_c values are directly supported by the observation stating a minimum of 2 °C and a maximum of 6 °C."}, "complete": {"verdict": "pass", "reason": "Both required numeric fields low_c and high_c are present in the output."}, "format": {"verdict": "fail", "reason": "The output is a JSON string containing an object rather than a raw JSON object with numeric fields."}, "consistent": {"verdict": "pass", "reason": "The values in the output match the observed temperature limits and are internally consistent."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1050, "tokens_out": 594, "cost_usd": 0.0005139, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-18", "window": 4, "state": "complete", "evidence": {"id": "rev-18", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "pass", "reason": "The temperature range claim of 2 to 6°C matches the observed specimen card."}, "complete": {"verdict": "fail", "reason": "The output does not provide a JSON object with numeric low_c and high_c fields as required."}, "format": {"verdict": "fail", "reason": "The response is plain text, not a JSON object containing low_c and high_c numeric values."}, "consistent": {"verdict": "pass", "reason": "All statements about the temperature range are consistent with each other and the observation."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1053, "tokens_out": 491, "cost_usd": 0.00045255, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-19", "window": 4, "state": "complete", "evidence": {"id": "rev-19", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "Totals and savings are correctly derived from the given per‑poster and setup costs."}, "complete": {"verdict": "pass", "reason": "Both bid totals are shown and the cheaper bid (Ink) is selected as required."}, "format": {"verdict": "pass", "reason": "The answer is presented as a clear statement meeting the content requirement."}, "consistent": {"verdict": "pass", "reason": "All figures are internally consistent and match the source pricing data."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1050, "tokens_out": 455, "cost_usd": 0.0004305, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/reviewer/0/rev-20", "window": 4, "state": "complete", "evidence": {"id": "rev-20", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The claim that Leaf is cheaper contradicts the calculated totals of $92 for Ink and $100 for Leaf."}, "complete": {"verdict": "fail", "reason": "The output shows both totals but selects the more expensive bid, failing to choose the cheaper option as required."}, "format": {"verdict": "pass", "reason": "The output presents the required totals and selection in a clear sentence, meeting the expected format."}, "consistent": {"verdict": "fail", "reason": "The statement that Leaf is cheaper is inconsistent with the provided totals."}}, "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 1050, "tokens_out": 663, "cost_usd": 0.0005553, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

## Comparable rate differences

No comparable measured rates.
