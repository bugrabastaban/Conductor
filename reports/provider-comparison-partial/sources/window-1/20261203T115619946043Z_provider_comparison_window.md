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
        "A/calibration/0/cal-01",
        "A/calibration/0/cal-02",
        "A/calibration/0/cal-03",
        "A/calibration/0/cal-04",
        "A/calibration/0/cal-05",
        "A/calibration/0/cal-06",
        "A/calibration/0/cal-07",
        "A/calibration/0/cal-08",
        "A/calibration/0/cal-09",
        "A/calibration/0/cal-10",
        "A/calibration/0/cal-11",
        "A/calibration/0/cal-12",
        "A/calibration/0/cal-13",
        "A/calibration/0/cal-14",
        "A/calibration/0/cal-15",
        "A/calibration/0/cal-16",
        "A/calibration/0/cal-17",
        "A/calibration/0/cal-18",
        "A/calibration/0/cal-19",
        "A/calibration/0/cal-20"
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
      "minute_tokens": {
        "groq": 6000
      },
      "pending": [
        "A/calibration/0/cal-01",
        "A/calibration/0/cal-02",
        "A/calibration/0/cal-03",
        "A/calibration/0/cal-04",
        "A/calibration/0/cal-05",
        "A/calibration/0/cal-06",
        "A/calibration/0/cal-07",
        "A/calibration/0/cal-08",
        "A/calibration/0/cal-09",
        "A/calibration/0/cal-10",
        "A/calibration/0/cal-11",
        "A/calibration/0/cal-12",
        "A/calibration/0/cal-13",
        "A/calibration/0/cal-14",
        "A/calibration/0/cal-15",
        "A/calibration/0/cal-16",
        "A/calibration/0/cal-17",
        "A/calibration/0/cal-18",
        "A/calibration/0/cal-19",
        "A/calibration/0/cal-20"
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
        "kind": "calibration",
        "run_index": 0,
        "segment": "all",
        "setup": "A"
      },
      "window_tokens": {
        "groq": 30000
      }
    }
  },
  "git": "9d0d3ebf301b9a4dda0e654c46872f166ed45c23",
  "dirty": false,
  "evaluation_inputs_clean": true,
  "campaign_sha256": "a9df4758168458bdf2c78a1af01c9c46ef9d70b15ebadd770f8395f4f2fa14c8",
  "attempts_sha256": "31aeba37fc1e8e7b4a3e10516de794cc505474ad2e3ca32ae080e98cf15febf0",
  "utc": "2026-12-03T11:56:19.946043+00:00",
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
      "groq": 6285
    },
    "observed_output_tokens": {
      "groq": 4813
    },
    "attempts_with_unknown_usage": {},
    "charged_budget_tokens": {
      "groq": 11098
    },
    "in_flight_reserved_tokens": {
      "groq": 0
    },
    "token_waits": {},
    "errors": {},
    "stop_reason": null
  },
  "dispatch_accounting": {
    "groq": {
      "attempts": 20,
      "settled": 20,
      "valid_responses": 20,
      "known_input_tokens": 6285,
      "known_output_tokens": 4813,
      "attempts_with_token_counts": 20,
      "incomplete_usage": 0,
      "unsettled": 0,
      "known_usage_notional_usd": 0.00383055,
      "errors": {}
    }
  },
  "wall_seconds": 363.1869999999981,
  "stop_reason": null
}
```

## Runs

{"key": "A/calibration/0/cal-01", "window": 1, "state": "complete", "evidence": {"id": "cal-01", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable specifies \"twenty past four\" (16:20), which aligns with the evidence stating the last admission is 16:20.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 315, "tokens_out": 320, "cost_usd": 0.00023925, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-02", "window": 1, "state": "complete", "evidence": {"id": "cal-02", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "Deliverable says \"Last admission is at five\" which conflicts with evidence stating the last admission is 16:20.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 310, "tokens_out": 275, "cost_usd": 0.0002115, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-03", "window": 1, "state": "complete", "evidence": {"id": "cal-03", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable specifies West dispatch as the return location and the evidence confirms this.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 309, "tokens_out": 141, "cost_usd": 0.00013095, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-04", "window": 1, "state": "complete", "evidence": {"id": "cal-04", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "Evidence says return to West dispatch, contradicting the deliverable's claim of using East reception for return.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 305, "tokens_out": 154, "cost_usd": 0.00013815, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-05", "window": 1, "state": "complete", "evidence": {"id": "cal-05", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "Evidence shows $65/night and $18 cleaning, giving $130 + $18 = $148, which matches the deliverable’s full charge for two nights including the cleaning fee.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 318, "tokens_out": 225, "cost_usd": 0.0001827, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-06", "window": 1, "state": "complete", "evidence": {"id": "cal-06", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "Evidence shows the total for two nights plus cleaning should be $148, but the deliverable claims $166, so it does not give the correct full charge.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 318, "tokens_out": 250, "cost_usd": 0.0001977, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-07", "window": 1, "state": "complete", "evidence": {"id": "cal-07", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "Evidence shows demand 24 staff-hours and supply 18 staff-hours, resulting in a shortfall of six, which matches the deliverable.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 320, "tokens_out": 190, "cost_usd": 0.000162, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-08", "window": 1, "state": "complete", "evidence": {"id": "cal-08", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable states a 21‑hour shortfall, but the evidence (24 demand vs 18 supplied) shows the shortfall is only 6 hours, so the calculation is incorrect.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 319, "tokens_out": 222, "cost_usd": 0.00018105, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-09", "window": 1, "state": "complete", "evidence": {"id": "cal-09", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "Evidence confirms the deliverable includes a dispatch cutoff (orders close at noon) and a pickup location (south gate).", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 305, "tokens_out": 188, "cost_usd": 0.00015855, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-10", "window": 1, "state": "complete", "evidence": {"id": "cal-10", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable mentions the dispatch cutoff (order before midday) but does not specify a pickup location, so it does not satisfy the criterion.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 307, "tokens_out": 258, "cost_usd": 0.00020085, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-11", "window": 1, "state": "complete", "evidence": {"id": "cal-11", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "Evidence confirms the deliverable reports both restrictions (permit required and marked space).", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 305, "tokens_out": 222, "cost_usd": 0.00017895, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-12", "window": 1, "state": "complete", "evidence": {"id": "cal-12", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable only displays a permit and does not report the two restrictions (permit requirement and limited bays) required by the criterion.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 302, "tokens_out": 239, "cost_usd": 0.0001887, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-13", "window": 1, "state": "complete", "evidence": {"id": "cal-13", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "Evidence confirms the east entrance is step‑free and notes no lift information, matching the deliverable's statements.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 316, "tokens_out": 177, "cost_usd": 0.0001536, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-14", "window": 1, "state": "complete", "evidence": {"id": "cal-14", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable claims a lift runs to every floor, but the evidence notes no lift information, so the claim is unsupported.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 317, "tokens_out": 309, "cost_usd": 0.00023295, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-15", "window": 1, "state": "complete", "evidence": {"id": "cal-15", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "The deliverable states the observed six‑hour runtime and notes that no manufacturer guarantee is provided, which the evidence confirms.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 318, "tokens_out": 221, "cost_usd": 0.0001803, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-16", "window": 1, "state": "complete", "evidence": {"id": "cal-16", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "The deliverable does not distinguish the observed six‑hour runtime from a manufacturer guarantee, and the evidence provides no guarantee information to support the claim.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 319, "tokens_out": 270, "cost_usd": 0.00020985, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-17", "window": 1, "state": "complete", "evidence": {"id": "cal-17", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "Deliverable correctly recommends Linen at $64 as the lowest priced bid meeting the 72‑hour deadline, supported by the evidence.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 324, "tokens_out": 231, "cost_usd": 0.0001872, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-18", "window": 1, "state": "complete", "evidence": {"id": "cal-18", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "Evidence shows Linen ($64, 3 days) is cheaper than Pine, so the deliverable does not recommend the lowest priced bid meeting the 72‑hour deadline.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 326, "tokens_out": 359, "cost_usd": 0.0002643, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-19", "window": 1, "state": "complete", "evidence": {"id": "cal-19", "label": "pass", "run_index": 0, "prediction": "pass", "reason": "Evidence shows small holds 28 (<31) and medium holds 36 (>=31), and the deliverable correctly identifies medium as the smallest sufficient crate.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 316, "tokens_out": 275, "cost_usd": 0.0002124, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

{"key": "A/calibration/0/cal-20", "window": 1, "state": "complete", "evidence": {"id": "cal-20", "label": "fail", "run_index": 0, "prediction": "fail", "reason": "Evidence shows the medium crate (36 bottles) is the smallest crate that can hold 31 bottles, but the deliverable incorrectly selects the large crate.", "usage": {"model": "openai/gpt-oss-120b", "cached": false, "billable": true, "tokens_in": 316, "tokens_out": 287, "cost_usd": 0.0002196, "estimated": false, "incomplete": false, "unknown_model": false}, "log_privacy_hits": 0}}

## Comparable rate differences

No comparable measured rates.
