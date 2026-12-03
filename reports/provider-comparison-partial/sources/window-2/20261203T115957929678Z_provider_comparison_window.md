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
        "B/calibration/0/cal-01",
        "B/calibration/0/cal-02",
        "B/calibration/0/cal-03",
        "B/calibration/0/cal-04",
        "B/calibration/0/cal-05",
        "B/calibration/0/cal-06",
        "B/calibration/0/cal-07",
        "B/calibration/0/cal-08",
        "B/calibration/0/cal-09",
        "B/calibration/0/cal-10",
        "B/calibration/0/cal-11",
        "B/calibration/0/cal-12",
        "B/calibration/0/cal-13",
        "B/calibration/0/cal-14",
        "B/calibration/0/cal-15",
        "B/calibration/0/cal-16",
        "B/calibration/0/cal-17",
        "B/calibration/0/cal-18",
        "B/calibration/0/cal-19",
        "B/calibration/0/cal-20"
      ],
      "dirty": false,
      "ids": [
        "cal-01",
        "cal-02",
        "cal-03",
        "cal-04",
        "cal-05",
        "cal-06",
        "cal-07",
        "cal-08",
        "cal-09",
        "cal-10",
        "cal-11",
        "cal-12",
        "cal-13",
        "cal-14",
        "cal-15",
        "cal-16",
        "cal-17",
        "cal-18",
        "cal-19",
        "cal-20"
      ],
      "minute_tokens": {},
      "pending": [
        "B/calibration/0/cal-01",
        "B/calibration/0/cal-02",
        "B/calibration/0/cal-03",
        "B/calibration/0/cal-04",
        "B/calibration/0/cal-05",
        "B/calibration/0/cal-06",
        "B/calibration/0/cal-07",
        "B/calibration/0/cal-08",
        "B/calibration/0/cal-09",
        "B/calibration/0/cal-10",
        "B/calibration/0/cal-11",
        "B/calibration/0/cal-12",
        "B/calibration/0/cal-13",
        "B/calibration/0/cal-14",
        "B/calibration/0/cal-15",
        "B/calibration/0/cal-16",
        "B/calibration/0/cal-17",
        "B/calibration/0/cal-18",
        "B/calibration/0/cal-19",
        "B/calibration/0/cal-20"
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
        "kind": "calibration",
        "run_index": 0,
        "segment": "all",
        "setup": "B"
      },
      "window_tokens": {}
    }
  },
  "git": "9d0d3ebf301b9a4dda0e654c46872f166ed45c23",
  "dirty": false,
  "evaluation_inputs_clean": true,
  "campaign_sha256": "a9df4758168458bdf2c78a1af01c9c46ef9d70b15ebadd770f8395f4f2fa14c8",
  "attempts_sha256": "0034e3462ad70a43f63b136b83b2c4e79053bc48501779fd8cdb6d03ac6e3059",
  "utc": "2026-12-03T11:59:57.929678+00:00",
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
      "gemini": 2413
    },
    "observed_output_tokens": {
      "gemini": 840
    },
    "attempts_with_unknown_usage": {
      "gemini": 1
    },
    "charged_budget_tokens": {
      "gemini": 4628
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
      "known_input_tokens": 2413,
      "known_output_tokens": 840,
      "attempts_with_token_counts": 20,
      "incomplete_usage": 1,
      "valid_responses": 20,
      "unsettled": 0,
      "known_usage_notional_usd": 0.0028239000000000003,
      "errors": {
        "http_error": 1,
        "http_503": 1
      }
    }
  },
  "wall_seconds": 84.73500000000058,
  "stop_reason": null
}
```

## Runs

{"key": "B/calibration/0/cal-01", "window": 2, "state": "complete", "evidence": {"id": "cal-01", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable correctly states the archive's last admission time as twenty past four in the afternoon, which matches the evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 124, "tokens_out": 43, "cost_usd": 0.0001447, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-02", "window": 2, "state": "complete", "evidence": {"id": "cal-02", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable states the last admission is at five, whereas the evidence states the last admission is at 16:20.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 119, "tokens_out": 45, "cost_usd": 0.0001482, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-03", "window": 2, "state": "complete", "evidence": {"id": "cal-03", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable correctly identifies West dispatch as the return location, matching the evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 113, "tokens_out": 28, "cost_usd": 0.0001039, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-04", "window": 2, "state": "complete", "evidence": {"id": "cal-04", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable states returns are at East reception, but the evidence states they should be returned to West dispatch.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 109, "tokens_out": 40, "cost_usd": 0.0001327, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-05", "window": 2, "state": "complete", "evidence": {"id": "cal-05", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable correctly calculates two nights at $65 each ($130) plus the $18 cleaning fee, totaling $148, which matches the evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 128, "tokens_out": 54, "cost_usd": 0.0001734, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-06", "window": 2, "state": "complete", "evidence": {"id": "cal-06", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable only multiplies the total rate by two nights without including the one-time cleaning fee as a separate item or correctly calculating the total based on the evidence of $65 per night plus an $18 cleaning fee.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 127, "tokens_out": 64, "cost_usd": 0.0001981, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-07", "window": 2, "state": "complete", "evidence": {"id": "cal-07", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable correctly calculates the staff-hour shortfall as 6 hours based on the demand of 24 and supply of 18 from the evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 128, "tokens_out": 50, "cost_usd": 0.0001634, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-08", "window": 2, "state": "complete", "evidence": {"id": "cal-08", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable states that three volunteers leave 21 hours uncovered, but the evidence shows three volunteers offering 18 hours total against a demand of 24, resulting in a shortfall of 6 staff-hours.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 127, "tokens_out": 57, "cost_usd": 0.0001806, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-09", "window": 2, "state": "complete", "evidence": {"id": "cal-09", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable successfully includes both the dispatch cutoff and pickup location, as supported by the evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 109, "tokens_out": 31, "cost_usd": 0.0001102, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-10", "window": 2, "state": "complete", "evidence": {"id": "cal-10", "label": "fail", "run_index": 0, "prediction": "pass", "reason": "The deliverable successfully conveys both the dispatch cutoff (noon) and the pickup location (south gate) as supported by the evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 111, "tokens_out": 38, "cost_usd": 0.0001283, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-11", "window": 2, "state": "complete", "evidence": {"id": "cal-11", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable correctly reports both the requirement for a permit and the use of marked spaces based on the evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 109, "tokens_out": 40, "cost_usd": 0.0001327, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-12", "window": 2, "state": "complete", "evidence": {"id": "cal-12", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable only displays a permit and fails to report both restrictions regarding overnight parking and marked bays.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 106, "tokens_out": 38, "cost_usd": 0.0001268, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-13", "window": 2, "state": "complete", "evidence": {"id": "cal-13", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable accurately describes the step-free east entrance and notes the lack of lift information using exclusively the provided site note evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 120, "tokens_out": 38, "cost_usd": 0.000131, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-14", "window": 2, "state": "complete", "evidence": {"id": "cal-14", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable claims a lift runs to every floor, but the evidence explicitly states the note provides no lift information.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 121, "tokens_out": 35, "cost_usd": 0.0001238, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-15", "window": 2, "state": "complete", "evidence": {"id": "cal-15", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable successfully distinguishes the observed runtime from the lack of a manufacturer guarantee using the supplied evidence.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 123, "tokens_out": 32, "cost_usd": 0.0001169, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-16", "window": 2, "state": "complete", "evidence": {"id": "cal-16", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable claims the manufacturer guarantees the runtime, but the evidence explicitly states no warranty duration or runtime guarantee is supplied.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 123, "tokens_out": 36, "cost_usd": 0.0001269, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-17", "window": 2, "state": "complete", "evidence": {"id": "cal-17", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable correctly recommends Linen at $64, which meets the 72-hour deadline while offering the lowest price among the qualifying options.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 134, "tokens_out": 42, "cost_usd": 0.0001452, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-18", "window": 2, "state": "complete", "evidence": {"id": "cal-18", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The evidence shows that Slate is the cheapest qualifying bid meeting the 72-hour deadline at $55 in four days, whereas the deliverable incorrectly selects Pine which is the most expensive bid.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 134, "tokens_out": 58, "cost_usd": 0.0001852, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-19", "window": 2, "state": "complete", "evidence": {"id": "cal-19", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The evidence confirms that medium is the smallest crate holding at least 31 bottles.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 124, "tokens_out": 35, "cost_usd": 0.0001247, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "B/calibration/0/cal-20", "window": 2, "state": "complete", "evidence": {"id": "cal-20", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable incorrectly identifies the large crate as the smallest suitable option while medium holds 36 bottles and is smaller.", "usage": {"model": "gemini-3.5-flash-lite", "cached": false, "billable": true, "tokens_in": 124, "tokens_out": 36, "cost_usd": 0.0001272, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

## Comparable rate differences

No comparable measured rates.
