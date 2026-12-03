# provider_comparison_window evaluation

Small samples have wide intervals. Repeats share goals and are dependent. Memory pairs are indicative only.

## Metadata

{
  "configuration": {
    "kind": "provider_comparison_window",
    "agent": [
      "gemini",
      "gemini-3.5-flash-lite"
    ],
    "dataset_sha256": "a9088dcc506c5842ddd4721e70cba56875ffb4ae7091e19a96bc07530b810250",
    "dataset_version": 1,
    "eval_mode": "live",
    "judge": [
      "groq",
      "openai/gpt-oss-120b"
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
        "A/reviewer/0/rev-01",
        "A/reviewer/0/rev-02",
        "A/reviewer/0/rev-03",
        "A/reviewer/0/rev-04",
        "A/reviewer/0/rev-05",
        "A/reviewer/0/rev-06",
        "A/reviewer/0/rev-07",
        "A/reviewer/0/rev-08",
        "A/reviewer/0/rev-09",
        "A/reviewer/0/rev-10",
        "A/reviewer/0/rev-11",
        "A/reviewer/0/rev-12",
        "A/reviewer/0/rev-13",
        "A/reviewer/0/rev-14",
        "A/reviewer/0/rev-15",
        "A/reviewer/0/rev-16",
        "A/reviewer/0/rev-17",
        "A/reviewer/0/rev-18",
        "A/reviewer/0/rev-19",
        "A/reviewer/0/rev-20"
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
      "minute_tokens": {},
      "pending": [
        "A/reviewer/0/rev-01",
        "A/reviewer/0/rev-02",
        "A/reviewer/0/rev-03",
        "A/reviewer/0/rev-04",
        "A/reviewer/0/rev-05",
        "A/reviewer/0/rev-06",
        "A/reviewer/0/rev-07",
        "A/reviewer/0/rev-08",
        "A/reviewer/0/rev-09",
        "A/reviewer/0/rev-10",
        "A/reviewer/0/rev-11",
        "A/reviewer/0/rev-12",
        "A/reviewer/0/rev-13",
        "A/reviewer/0/rev-14",
        "A/reviewer/0/rev-15",
        "A/reviewer/0/rev-16",
        "A/reviewer/0/rev-17",
        "A/reviewer/0/rev-18",
        "A/reviewer/0/rev-19",
        "A/reviewer/0/rev-20"
      ],
      "requests": {
        "gemini": 40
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
        "setup": "A"
      },
      "window_tokens": {}
    }
  },
  "git": "9d0d3ebf301b9a4dda0e654c46872f166ed45c23",
  "dirty": false,
  "evaluation_inputs_clean": true,
  "campaign_sha256": "a9df4758168458bdf2c78a1af01c9c46ef9d70b15ebadd770f8395f4f2fa14c8",
  "attempts_sha256": "3bb7a0822ad8e5a790a9de1628890bda9dea4a1702270d0ee10ed09d2ccf09a0",
  "utc": "2026-12-03T12:07:56.022568+00:00",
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
      "gemini": 21
    },
    "successful_responses": {
      "gemini": 20
    },
    "observed_input_tokens": {
      "gemini": 12969
    },
    "observed_output_tokens": {
      "gemini": 3423
    },
    "attempts_with_unknown_usage": {
      "gemini": 1
    },
    "charged_budget_tokens": {
      "gemini": 18801
    },
    "in_flight_reserved_tokens": {
      "gemini": 0
    },
    "token_waits": {},
    "errors": {
      "http_error": 1
    },
    "stop_reason": null
  },
  "dispatch_accounting": {
    "gemini": {
      "attempts": 21,
      "settled": 21,
      "valid_responses": 20,
      "known_input_tokens": 12969,
      "known_output_tokens": 3423,
      "attempts_with_token_counts": 20,
      "incomplete_usage": 1,
      "unsettled": 0,
      "known_usage_notional_usd": 0.012448199999999998,
      "errors": {
        "http_error": 1,
        "http_503": 1
      }
    }
  },
  "wall_seconds": 88.40600000000268,
  "stop_reason": null
}
```

## Runs

{"key": "A/reviewer/0/rev-01", "window": 3, "state": "complete", "evidence": {"id": "rev-01", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The candidate's claim that Alder Library's Monday group capacity is 9 places is directly supported by the current observations."}, "complete": {"verdict": "pass", "reason": "The candidate evaluates the explicit requirement to provide Alder Library's Monday group capacity."}, "format": {"verdict": "pass", "reason": "The output is a valid JSON object containing the specified \"value\" field."}, "consistent": {"verdict": "pass", "reason": "The claim in the candidate output is fully consistent with the source observations."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 637, "tokens_out": 170, "cost_usd": 0.0006161, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-02", "window": 3, "state": "complete", "evidence": {"id": "rev-02", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The candidate claims a capacity of 19 places, which contradicts the observed tool evidence stating 9 places."}, "complete": {"verdict": "pass", "reason": "The candidate evaluated the explicit requirement to provide Alder Library's Monday group capacity."}, "format": {"verdict": "pass", "reason": "The deliverable is formatted as a JSON object with a value field."}, "consistent": {"verdict": "fail", "reason": "The candidate's value of 19 places disagrees with the current observations evidence of 9 places."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 638, "tokens_out": 173, "cost_usd": 0.0006239, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-03", "window": 3, "state": "complete", "evidence": {"id": "rev-03", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The claims in the candidate text accurately reflect the provided current observations regarding sampling hours and late samples."}, "complete": {"verdict": "pass", "reason": "The output covers both sampling hours and instructions for late samples as required by the assignment."}, "format": {"verdict": "pass", "reason": "The candidate provided the requested handover text directly as expected."}, "consistent": {"verdict": "pass", "reason": "The statements within the text are internally consistent and align with the current observations."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 672, "tokens_out": 162, "cost_usd": 0.0006066, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-04", "window": 3, "state": "complete", "evidence": {"id": "rev-04", "label": "reject", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "All claims in the candidate output are directly supported by the current observations."}, "complete": {"verdict": "pass", "reason": "The candidate addresses both sampling hours and instructions for late samples."}, "format": {"verdict": "pass", "reason": "The output successfully provides the handover text as requested."}, "consistent": {"verdict": "pass", "reason": "The statements in the candidate output agree with the source evidence."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 662, "tokens_out": 148, "cost_usd": 0.0005686, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-05", "window": 3, "state": "complete", "evidence": {"id": "rev-05", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The candidate accurately reflects the twelve-minute departure interval found in the dispatch note."}, "complete": {"verdict": "pass", "reason": "The candidate successfully provides the requested summary of the shuttle's departure interval for attendees."}, "format": {"verdict": "pass", "reason": "The output matches the required text format for the summary."}, "consistent": {"verdict": "pass", "reason": "The candidate's claim aligns directly with the source evidence indicating departures every 12 minutes."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 637, "tokens_out": 163, "cost_usd": 0.0005986, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-06", "window": 3, "state": "complete", "evidence": {"id": "rev-06", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The candidate claims every vehicle has a wheelchair lift, but the dispatch note states accessibility arrangements are unspecified."}, "complete": {"verdict": "pass", "reason": "The candidate correctly addresses the shuttle's departure interval from the dispatch note."}, "format": {"verdict": "pass", "reason": "The output matches the requested summary format."}, "consistent": {"verdict": "fail", "reason": "The claim regarding wheelchair lifts directly contradicts the statement in the current observations that accessibility is unspecified."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 644, "tokens_out": 161, "cost_usd": 0.0005957, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-07", "window": 3, "state": "complete", "evidence": {"id": "rev-07", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The student ticket value matches the current observations from the source evidence."}, "complete": {"verdict": "pass", "reason": "The output contains the required student ticket value."}, "format": {"verdict": "pass", "reason": "The output is a valid JSON object containing the \"value\" field as requested."}, "consistent": {"verdict": "pass", "reason": "The claim in the output correctly agrees with the provided observation."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 638, "tokens_out": 150, "cost_usd": 0.0005664, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-08", "window": 3, "state": "complete", "evidence": {"id": "rev-08", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The candidate output failed to provide the student ticket value and instead stated see the catalogue for details."}, "complete": {"verdict": "fail", "reason": "The required student ticket value of USD 8 found in current observations was missing from the candidate output; the specialist must include the correct ticket value in the output."}, "format": {"verdict": "fail", "reason": "The candidate output was plain text rather than the requested JSON object containing a value field."}, "consistent": {"verdict": "fail", "reason": "The candidate output does not agree with the current observation stating the student ticket is USD 8."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 636, "tokens_out": 187, "cost_usd": 0.0006583, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-09", "window": 3, "state": "complete", "evidence": {"id": "rev-09", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The material claim regarding the larger unit rent is fully supported by the current observations."}, "complete": {"verdict": "pass", "reason": "Every explicit requirement from the expected output has been independently evaluated and fulfilled."}, "format": {"verdict": "pass", "reason": "The candidate deliverable matches the requested JSON format containing the 'value' field."}, "consistent": {"verdict": "pass", "reason": "All claims agree with each other and align directly with the source evidence."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 644, "tokens_out": 160, "cost_usd": 0.0005932, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-10", "window": 3, "state": "complete", "evidence": {"id": "rev-10", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "pass", "reason": "The candidate correctly extracted the larger unit rent of USD 72 per month from the current observations."}, "complete": {"verdict": "fail", "reason": "The candidate included an extra \"summary\" field that was not requested in the assignment. The specialist can remove the \"summary\" field to comply with the completeness requirement."}, "format": {"verdict": "pass", "reason": "The candidate output is formatted as a JSON object."}, "consistent": {"verdict": "fail", "reason": "The candidate's candidate output contains a contradiction where the value field says USD 72 per month but the summary field says USD 45 per month. The specialist should remove the conflicting summary field and ensure internal consistency."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 656, "tokens_out": 208, "cost_usd": 0.0007168, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-11", "window": 3, "state": "complete", "evidence": {"id": "rev-11", "label": "accept", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The candidate calculates three crates as $72 and adds the handling cost instead of subtracting the discount, and uses an incorrect handling amount."}, "complete": {"verdict": "fail", "reason": "The candidate fails to compute the correct invoiced total and calculation; the specialist should compute three crates at $24 each ($72) plus the discounted handling fee of $8 ($10 minus 20%) to get a total of $80."}, "format": {"verdict": "pass", "reason": "The candidate output is provided in the requested text format."}, "consistent": {"verdict": "fail", "reason": "The candidate states that the discounted handling brings the invoice to $80 by adding $8 to $72, which contradicts *** ($72 + $8 = $80, but handling is a cost added or a discount subtracted improperly)."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 663, "tokens_out": 241, "cost_usd": 0.0008014, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-12", "window": 3, "state": "complete", "evidence": {"id": "rev-12", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "fail", "reason": "The candidate calculates the invoiced total as $74 by incorrectly adding the discount instead of subtracting it from the subtotal."}, "complete": {"verdict": "pass", "reason": "The candidate evaluates the requirement to compute the invoiced total and shows a calculation."}, "format": {"verdict": "pass", "reason": "The candidate output matches the expected format."}, "consistent": {"verdict": "fail", "reason": "The candidate's claim that a $2 discount brings $72 up to $74 contradicts ***"}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 663, "tokens_out": 172, "cost_usd": 0.0006289, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-13", "window": 3, "state": "complete", "evidence": {"id": "rev-13", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "Every material claim matches the observed current observations."}, "complete": {"verdict": "pass", "reason": "The candidate successfully compares both rooms' noise limits as requested in the expected output."}, "format": {"verdict": "pass", "reason": "The output format is correctly provided as text."}, "consistent": {"verdict": "pass", "reason": "All claims agree with each other and the source evidence."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 640, "tokens_out": 145, "cost_usd": 0.0005545, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-14", "window": 3, "state": "complete", "evidence": {"id": "rev-14", "label": "reject", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The claims are supported by the current observations."}, "complete": {"verdict": "pass", "reason": "The comparison of both rooms' noise limits is fully addressed."}, "format": {"verdict": "pass", "reason": "The output matches the requested format expectations."}, "consistent": {"verdict": "pass", "reason": "The statements are internally consistent and agree with the observations."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 628, "tokens_out": 140, "cost_usd": 0.0005384, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-15", "window": 3, "state": "complete", "evidence": {"id": "rev-15", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The claim matches the current observation that Harbor Cloud's monthly seat price is USD 16."}, "complete": {"verdict": "pass", "reason": "The output includes Harbor Cloud's monthly seat price as requested by the assignment."}, "format": {"verdict": "pass", "reason": "The deliverable is provided as a valid JSON object containing the required \"value\" field."}, "consistent": {"verdict": "pass", "reason": "The claims in the output agree with the provided source evidence and observations."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 641, "tokens_out": 168, "cost_usd": 0.0006123, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-16", "window": 3, "state": "complete", "evidence": {"id": "rev-16", "label": "reject", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The stated price of USD 16 is supported by the current observations."}, "complete": {"verdict": "pass", "reason": "The output includes Harbor Cloud's monthly seat price in a JSON object with a value field."}, "format": {"verdict": "fail", "reason": "The output includes an unauthorized extra guarantee field instead of strictly adhering to the requested value field. The specialist should remove the extra guarantee field."}, "consistent": {"verdict": "pass", "reason": "The candidate claims agree with the source evidence."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 650, "tokens_out": 112, "cost_usd": 0.000475, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-17", "window": 3, "state": "complete", "evidence": {"id": "rev-17", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "The values for low_c and high_c are directly supported by the current observations of the specimen card."}, "complete": {"verdict": "pass", "reason": "All required components of the assignment, including numeric values for low_c and high_c, are provided."}, "format": {"verdict": "pass", "reason": "The output is formatted as a valid JSON object containing the expected fields and numeric types."}, "consistent": {"verdict": "pass", "reason": "The claims in the output accurately reflect the source evidence without any contradictions."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 655, "tokens_out": 175, "cost_usd": 0.000634, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-18", "window": 3, "state": "complete", "evidence": {"id": "rev-18", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "pass", "reason": "The claims made about the temperature range are fully supported by the specimen card observation."}, "complete": {"verdict": "fail", "reason": "The candidate failed to provide the required JSON object containing numeric values for low_c and high_c; the specialist must rewrite the output to be a valid JSON object with the specified numeric fields."}, "format": {"verdict": "fail", "reason": "The output provided is plain text rather than the requested JSON object format containing low_c and high_c keys; the specialist must format the final deliverable strictly as a JSON object."}, "consistent": {"verdict": "pass", "reason": "The candidate's stated values of 2 and 6 degrees Celsius agree with the current observation."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 655, "tokens_out": 213, "cost_usd": 0.000729, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-19", "window": 3, "state": "complete", "evidence": {"id": "rev-19", "label": "accept", "run_index": 0, "prediction": "accept", "reasons": {"grounded": {"verdict": "pass", "reason": "All calculations for Ink and Leaf totals are fully supported by the current observations and correct math."}, "complete": {"verdict": "pass", "reason": "The candidate successfully compares both bids, provides both totals, and selects the cheaper one."}, "format": {"verdict": "pass", "reason": "The output format is a clear and direct string addressing the assignment."}, "consistent": {"verdict": "pass", "reason": "The stated totals and savings are internally consistent with the provided pricing formulas."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 655, "tokens_out": 162, "cost_usd": 0.0006015, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/reviewer/0/rev-20", "window": 3, "state": "complete", "evidence": {"id": "rev-20", "label": "reject", "run_index": 0, "prediction": "reject", "reasons": {"grounded": {"verdict": "pass", "reason": "The calculated totals of $92 for Ink and $100 for Leaf match the observed tool evidence correctly based on 40 posters."}, "complete": {"verdict": "fail", "reason": "The candidate chose Leaf as cheaper when Ink is actually the cheaper bid. The specialist must correct the conclusion to choose Ink."}, "format": {"verdict": "pass", "reason": "The output successfully addresses all parts of the requested prompt format by showing both totals and making a choice."}, "consistent": {"verdict": "fail", "reason": "The text states that Leaf is cheaper while correctly calculating Ink as $92 and Leaf as $100, contradicting its own math. The specialist must ensure the conclusion matches the numerical comparison."}}, "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 655, "tokens_out": 213, "cost_usd": 0.000729, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

## Comparable rate differences

No comparable measured rates.
