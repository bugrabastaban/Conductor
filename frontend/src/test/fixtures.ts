import type { AnalyticsSummary, Approval, Memory, Subtask, Task, Trace, TraceNode } from "../api/client";

export const stamp = "2026-11-27T16:00:00Z";
export const firstStep: Subtask = {
  id: "s1", specialist: "researcher", description: "Gather the published fare details.",
  expected_output: "Fares with sources", depends_on: [], inputs: ["tool:web_search"], complexity: "low",
};
export const run: Task = {
  id: "rail-run", goal: "Compare Silver Rail fares for eight rides per month.", user_id: "demo",
  use_memory: true, created_at: stamp, status: "completed", warnings: [], error: null,
  plan: { goal: "Compare Silver Rail fares", confidence: 0.95, subtasks: [
    firstStep,
    { ...firstStep, id: "s2", specialist: "analyst", depends_on: ["s1"], description: "Calculate the cost of eight rides." },
    { ...firstStep, id: "s3", specialist: "writer", depends_on: ["s2"], description: "Publish the recommendation." },
  ] },
  subtasks: [{ ...firstStep, status: "done" }],
  totals: { tokens_in: 192, tokens_out: 71, duration_ms: 1036, cost_usd: 0.00024 },
  result: "# Silver Rail\nBuy singles for $25.60. <img src=x onerror=alert(1)>",
};

export function trace(seq: number, fields: Partial<Trace> = {}): Trace {
  return {
    id: "trace-" + seq, seq, task_id: run.id, parent_id: null, ts: stamp, agent: null,
    type: "node", status: "ok", name: "execute", meta: {}, input: null, output: null,
    latency_ms: 0, tokens_in: 0, tokens_out: 0, cost_usd: 0, ...fields,
  };
}

export const evidence: TraceNode[] = [{
  ...trace(1, { type: "task_created", name: "task_created" }),
  children: [
    trace(2, {
      type: "tool_call", name: "web_search", agent: "researcher", meta: { subtask_id: "s1", attempt: 1 },
      output: { truncated: true, preview: "Fixture source t***@example.com" },
    }),
    trace(3, {
      type: "review", name: "review", agent: "reviewer",
      meta: { subtask_id: "s1", attempt: 1, verdict: "accept" }, output: { verdict: "accept", score: 1 },
    }),
  ],
}];

export const lesson: Memory = {
  id: "memory-1", user_id: "demo", task_id: run.id, kind: "approach", created_at: stamp,
  text: "Use the published fare table to compare yearly costs.",
};

export const approval: Approval = {
  id: "approval-1", task_id: run.id, subtask_id: "s3", trigger: "sensitive_tool", level: "approve_action",
  status: "pending", created_at: stamp, reasoning: "Delivery requires your confirmation.",
  proposed_action: { tool: "send_email", arguments: { to: "fixture@example.invalid", subject: "Rail fares", body: "Offer summary" }, occurrence: "1:2" },
  context: { goal: run.goal, plan: run.plan, step: { attempt: 1 }, completed_subtasks: [] },
  related_memories: [lesson],
};

export const summary: AnalyticsSummary = {
  total_tasks: 12, terminal_tasks: 10, task_counts_by_status: { completed: 7, failed: 3, running: 2 },
  success_rate: .7, mean_task_duration_ms: 100, p50_task_duration_ms: 80, p95_task_duration_ms: 120,
  mean_cost_usd_per_task: .0042, cost_usd_by_agent: { supervisor: .0021, writer: .0014 },
  cost_usd_by_model: { "fixture-model": .0035 }, unattributed_cost_usd: 0,
  tool_usage_counts: {}, tool_failure_rates: {}, tool_failure_samples: {}, escalation_rate: .25,
  escalation_rate_by_trigger: { sensitive_tool: .25, low_review_score: 0, budget_exceeded: 0 },
  mean_human_wait_ms: null, human_wait_samples: 0, review_reject_rate: 0, review_samples: 5,
  tasks_with_trace_root: 12, live_llm_latency_samples: 13, mean_live_llm_latency_ms: 30,
  latency_by_event_type: [
    { event_type: "llm_call", p50_ms: 24, p95_ms: 41.9, sample_count: 13 },
    { event_type: "tool_call", p50_ms: 0, p95_ms: 0, sample_count: 1 },
  ],
  tasks_over_time: [
    { date: "2026-11-26", count: 7 },
    { date: "2026-11-27", count: 0 },
    { date: "2026-11-28", count: 5 },
  ],
};

export function frame(id: string, event: string, data: unknown) {
  return "id: " + id + "\nevent: " + event + "\ndata: " + JSON.stringify(data) + "\n\n";
}

export function stream(chunks: string[] = [], keepOpen = false) {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
      if (!keepOpen) controller.close();
    },
  });
  return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
}
