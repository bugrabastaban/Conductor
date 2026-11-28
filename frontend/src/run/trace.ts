import type { Approval, Task, TaskStatus, Trace, TraceNode } from "../api/client";

export type RecordedEvent = { trace: Trace; historical: boolean };

export function flatten(nodes: TraceNode[]): RecordedEvent[] {
  return nodes.flatMap(({ children, ...trace }) => [
    { trace, historical: false },
    ...flatten(children ?? []),
  ]);
}

export function mergeTrace(previous: RecordedEvent[], incoming: RecordedEvent[]): RecordedEvent[] {
  const events = new Map(previous.map(event => [event.trace.id, event]));
  let changed = false;
  for (const event of incoming) {
    const prior = events.get(event.trace.id);
    if (!prior || (!prior.historical && event.historical)) {
      events.set(event.trace.id, event);
      changed = true;
    }
  }
  return changed ? [...events.values()].sort((a, b) => a.trace.seq - b.trace.seq) : previous;
}

export function nodeEvents(events: RecordedEvent[], subtaskId: string) {
  const owners = new Map<string, string>();
  return events.filter(({ trace }) => {
    const id = trace.meta.subtask_id ?? owners.get(trace.parent_id ?? "");
    if (typeof id === "string") owners.set(trace.id, id);
    return id === subtaskId;
  });
}

export function activeNodes(events: RecordedEvent[]) {
  const active = new Map<string, Trace>();
  for (const { trace } of events) {
    if (trace.type !== "node") continue;
    if (trace.meta.phase === "started") active.set(trace.id, trace);
    if (trace.meta.phase === "finished" && trace.parent_id) active.delete(trace.parent_id);
  }
  return [...active.values()];
}

function counter(value: unknown) {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

export function progress(events: RecordedEvent[]) {
  let attempt = 0;
  let revisions = 0;
  let retries = 0;
  let revisionEvents = 0;
  for (const { trace } of events) {
    attempt = Math.max(attempt, counter(trace.meta.attempt));
    revisions = Math.max(revisions, counter(trace.meta.review_cycles));
    if (trace.name === "review_revision") revisionEvents += 1;
    if (trace.name === "specialist_retry") retries += 1;
  }
  return { attempt, retries, revisions: Math.max(revisions, revisionEvents) };
}

export const isTerminal = (status?: TaskStatus) =>
  status === "completed" || status === "failed" || status === "rejected";

export function stages(task: Task, events: RecordedEvent[], waiting: Pick<Approval, "trigger">[] = []) {
  const running = activeNodes(events);
  const has = (name: string) => events.some(({ trace }) => trace.type === "node" && trace.name === name);
  const reviewing = running.some(trace => trace.name === "reviewer") ||
    task.subtasks?.some(step => step.status === "in_review");
  const executing = running.some(trace => ["researcher", "analyst", "writer"].includes(trace.name));
  const delivering = has("synthesis") || has("deliver");
  const dispatched = has("execute") || task.subtasks?.some(step => step.status !== "pending");
  const reviews = events.some(({ trace }) => trace.type === "review");
  if (task.status === "completed") return ["Complete", "Complete", "Complete", "Complete"] as const;
  if (task.status === "rejected") return ["Rejected", "Pending", "Pending", "Pending"] as const;
  if (task.status === "queued") return ["Queued", "Pending", "Pending", "Pending"] as const;
  if (!task.plan) return [task.status === "failed" ? "Failed" : "Active", "Pending", "Pending", "Pending"] as const;
  if (task.status === "awaiting_approval") {
    if (!dispatched || waiting.some(item => item.trigger === "low_plan_confidence")) {
      return ["Awaiting approval", "Pending", "Pending", "Pending"] as const;
    }
    if (waiting.some(item => item.trigger === "low_review_score")) {
      return ["Complete", "Paused", "Awaiting approval", "Pending"] as const;
    }
    return ["Complete", "Awaiting approval", reviews ? "Paused" : "Pending", "Pending"] as const;
  }
  const failed = task.status === "failed";
  return [
    "Complete",
    failed ? (dispatched ? "Stopped" : "Pending") :
      delivering || (!executing && reviewing) ? "Complete" : "Active",
    failed ? (reviews ? "Stopped" : "Pending") :
      delivering ? "Complete" : reviewing ? "Active" : reviews ? "In progress" : "Pending",
    failed && delivering ? "Failed" : delivering ? "Active" : "Pending",
  ] as const;
}
