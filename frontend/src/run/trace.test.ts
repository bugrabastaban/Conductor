import { expect, it } from "vitest";
import { run, trace } from "../test/fixtures";
import { activeNodes, mergeTrace, nodeEvents, progress, stages, type RecordedEvent } from "./trace";

const record = (seq: number, fields: Parameters<typeof trace>[1] = {}): RecordedEvent =>
  ({ trace: trace(seq, fields), historical: false });

it("reconciles an older trace snapshot with deduplicated replay and preserves cursor-independent order", () => {
  const initial = [record(4), record(9)];
  const events = mergeTrace(initial, [record(9), record(2), record(4)]);
  expect(events.map(event => event.trace.seq)).toEqual([2, 4, 9]);
  expect(mergeTrace(events, [record(9)])).toBe(events);
  expect(mergeTrace(events, [{ ...record(2), historical: true }])[0]?.historical).toBe(true);
});

it("keeps parallel branches and attempt histories separate", () => {
  const events = [
    record(1, { name: "researcher", meta: { phase: "started", subtask_id: "s1", attempt: 1 } }),
    record(2, { name: "analyst", meta: { phase: "started", subtask_id: "s2", attempt: 1 } }),
    record(3, { type: "tool_call", name: "calculator", parent_id: "trace-2" }),
    record(4, { name: "researcher", parent_id: "trace-1", meta: { phase: "finished" } }),
    record(5, { name: "specialist_retry", parent_id: "trace-1" }),
    record(6, { name: "researcher", meta: { phase: "started", subtask_id: "s1", attempt: 2 } }),
    record(7, { name: "review_revision", parent_id: "trace-6" }),
    record(8, { name: "researcher", meta: { phase: "started", subtask_id: "s1", attempt: 3, review_cycles: 1 } }),
  ];
  const merged = mergeTrace(events, [events[4]!, events[6]!]);
  expect(nodeEvents(merged, "s2").map(item => item.trace.seq)).toEqual([2, 3]);
  expect(progress(nodeEvents(merged, "s1"))).toEqual({ attempt: 3, retries: 1, revisions: 1 });
  expect(activeNodes(events).map(item => item.seq)).toEqual([2, 6, 8]);
});

it("maps queued, failed, approval and completed stages without requiring a graph", () => {
  expect(stages({ ...run, plan: null, status: "queued" }, [])[0]).toBe("Queued");
  expect(stages({ ...run, plan: null, status: "failed" }, [])[0]).toBe("Failed");
  expect(stages({ ...run, subtasks: [], status: "awaiting_approval" }, [])[0]).toBe("Awaiting approval");
  expect(stages(run, [])).toEqual(["Complete", "Complete", "Complete", "Complete"]);
});
