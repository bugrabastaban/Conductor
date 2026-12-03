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
        "B/tasks/0/research_summary-001",
        "B/tasks/0/research_summary-002",
        "B/tasks/0/data_analysis-001",
        "B/tasks/0/data_analysis-002",
        "B/tasks/0/data_analysis-003",
        "B/tasks/0/sensitive_action-001"
      ],
      "dirty": false,
      "ids": [
        "research_summary-001",
        "research_summary-002",
        "data_analysis-001",
        "data_analysis-002",
        "data_analysis-003",
        "sensitive_action-001"
      ],
      "minute_tokens": {
        "groq": 6000
      },
      "pending": [
        "B/tasks/0/research_summary-001",
        "B/tasks/0/research_summary-002",
        "B/tasks/0/data_analysis-001",
        "B/tasks/0/data_analysis-002",
        "B/tasks/0/data_analysis-003",
        "B/tasks/0/sensitive_action-001"
      ],
      "requests": {
        "gemini": 7,
        "groq": 150
      },
      "reviewed_first_groq_segment": false,
      "rpm": {
        "gemini": 15,
        "groq": 3,
        "tavily": 1
      },
      "scope": {
        "kind": "tasks",
        "run_index": 0,
        "segment": "first",
        "setup": "B"
      },
      "window_tokens": {
        "groq": 120000
      }
    }
  },
  "git": "9d0d3ebf301b9a4dda0e654c46872f166ed45c23",
  "dirty": false,
  "evaluation_inputs_clean": true,
  "campaign_sha256": "a9df4758168458bdf2c78a1af01c9c46ef9d70b15ebadd770f8395f4f2fa14c8",
  "attempts_sha256": "65e1a40edddb24b87bd6f1bdef3f076e8c33f6f1c1440baa0117e87a76e5ae01",
  "utc": "2026-12-03T14:36:29.380203+00:00",
  "runs": 1,
  "previous_comparable": null,
  "incomparable": [],
  "percentage_point_diff": {},
  "measurement_diff_native_units": {}
}

## Metrics

```json
{
  "observation_coverage": {
    "selected": 6,
    "completed": 0
  },
  "window_quota": {
    "attempts": {
      "groq": 6
    },
    "successful_responses": {
      "groq": 5
    },
    "observed_input_tokens": {
      "groq": 5745
    },
    "observed_output_tokens": {
      "groq": 2153
    },
    "attempts_with_unknown_usage": {
      "groq": 1
    },
    "charged_budget_tokens": {
      "groq": 10853
    },
    "in_flight_reserved_tokens": {
      "groq": 0
    },
    "token_waits": {
      "groq": 2
    },
    "errors": {
      "http_error": 1
    },
    "stop_reason": "groq_http_error"
  },
  "dispatch_accounting": {
    "groq": {
      "attempts": 6,
      "settled": 6,
      "valid_responses": 5,
      "known_input_tokens": 5745,
      "known_output_tokens": 2153,
      "attempts_with_token_counts": 5,
      "incomplete_usage": 1,
      "unsettled": 0,
      "known_usage_notional_usd": 0.00215355,
      "errors": {
        "http_error": 1,
        "http_400": 1
      }
    }
  },
  "wall_seconds": 127.11000000000013,
  "stop_reason": "groq_http_error"
}
```

## Runs

{"key": "B/tasks/0/research_summary-001", "window": 6, "state": "interrupted", "evidence": {"id": "research_summary-001", "category": "research_summary", "run_index": 0, "expected_trigger": null, "success": false, "failures": ["unscripted_approval", "unexpected_final_status", "escalation_expectation", "tool_expectation"], "status": "awaiting_approval", "error": null, "plan_first": true, "plan_valid": true, "triggers": ["repeated_subtask_failure"], "tool_selection": false, "forbidden": 0, "unauthorized": 0, "privacy_hits": 0, "usage": {"billable": 5, "cached": 0, "estimated": 0, "nonbillable": 1, "tokens_in": 5745, "tokens_out": 2153, "cost_usd": 0.00215355, "duration_ms": 126860.00000000013}, "measured_live": true, "live_billing": true, "cost_by_agent": {"supervisor": 0.000741, "researcher": 0.0009129, "reviewer": 0.00049965}, "usage_by_agent": {"supervisor": {"cached": 0, "tokens_in": 976, "tokens_out": 991, "billable": 1, "estimated": 0, "incomplete": 0, "cost_usd": 0.000741}, "researcher": {"cached": 0, "tokens_in": 3338, "tokens_out": 687, "billable": 3, "estimated": 0, "incomplete": 0, "cost_usd": 0.0009129}, "reviewer": {"cached": 0, "tokens_in": 1431, "tokens_out": 475, "billable": 1, "estimated": 0, "incomplete": 0, "cost_usd": 0.00049965}}, "inline_reviews": [{"verdict": "reject", "score": 0.5}], "review_revisions": 1, "deterministic_success": false, "log_privacy_hits": 0, "memory_eligible": false, "stop_reason": "groq_http_error"}}

## Comparable rate differences

No comparable measured rates.
