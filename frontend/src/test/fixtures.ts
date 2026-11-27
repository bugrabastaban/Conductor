import type { Subtask, Task, Trace, TraceNode } from "../api/client";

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
