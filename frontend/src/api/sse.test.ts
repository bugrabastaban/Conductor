import { describe, expect, it, vi } from "vitest";
import { followStream, streamCursor, type Connection, type Signal } from "./sse";
import { frame, run, stream, trace } from "../test/fixtures";

describe("stream cursor", () => {
  it("handles historical event pairs, transition to the journal, gaps and duplicates", () => {
    const signals: Signal[] = [];
    const state = streamCursor(run.id, value => signals.push(value));
    const write = (id: string, event: string, data: unknown) => state.receive({ id, event, data: JSON.stringify(data) });
    write("h:50:0", "trace", trace(1));
    write("h:50:0", "trace", trace(1));
    write("h:50:1", "approval", { task_id: run.id });
    write("e:4", "trace", trace(2));
    write("e:11", "status", { task_id: run.id, status: "running" });
    write("e:12", "trace", trace(3, { task_id: "another-run" }));
    write("h:90:0", "trace", trace(4));
    write("e:4", "trace", trace(2));
    expect(state.id).toBe("e:11");
    expect(signals.map(s => s.kind === "trace" ? s.historical : s.kind))
      .toEqual([true, "refresh", false, "refresh"]);
  });

  it("keeps task and global cursors separate", () => {
    const receive = vi.fn();
    const global = streamCursor(undefined, receive);
    const task = streamCursor(run.id, receive);
    global.receive({ id: "h:2:1", event: "approval", data: JSON.stringify({ task_id: run.id }) });
    global.receive({ id: "e:19", event: "status", data: JSON.stringify({ task_id: run.id }) });
    expect(global.id).toBe("e:19");
    expect(task.id).toBeUndefined();
    expect(receive).toHaveBeenCalledTimes(1);
  });
});

describe("connection", () => {
  it("resumes at the last ID without replaying duplicates and drains memory after completed status", async () => {
    vi.useFakeTimers();
    try {
      const states: Connection[] = [];
      const seen: Signal[] = [];
      const fetch = vi.fn()
        .mockResolvedValueOnce(stream([frame("e:90", "status", { task_id: run.id, status: "awaiting_approval" })]))
        .mockResolvedValueOnce(stream([
          frame("e:90", "status", { task_id: run.id }),
          frame("e:99", "status", { task_id: run.id, status: "completed" }),
          frame("e:106", "trace", trace(12, { type: "memory_written", name: "memory_written" })).slice(0, 40),
          frame("e:106", "trace", trace(12, { type: "memory_written", name: "memory_written" })).slice(40),
        ]));
      vi.stubGlobal("fetch", fetch);
      const reconcile = vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);
      const follow = followStream({
        url: "/api/tasks/rail-run/events", taskId: run.id, signal: new AbortController().signal,
        onSignal: event => seen.push(event), onState: state => states.push(state), reconcile,
        backoff: [500],
      });
      await vi.runAllTimersAsync();
      await follow;
      const options = fetch.mock.calls[1]?.[1] as RequestInit;
      expect(new Headers(options.headers).get("Last-Event-ID")).toBe("e:90");
      expect(reconcile.mock.calls.map(call => call[1])).toEqual([true, true]);
      expect(seen).toHaveLength(3);
      expect(seen[2]).toMatchObject({ kind: "trace", trace: { type: "memory_written" } });
      expect(states).toEqual(["connecting", "connected", "reconnecting", "connected", "disconnected"]);
    } finally { vi.useRealTimers(); }
  });

  it("retries a broken stream and bounds attempts after repeated failures", async () => {
    vi.useFakeTimers();
    try {
      const fetch = vi.fn().mockRejectedValue(new TypeError("disconnected"));
      vi.stubGlobal("fetch", fetch);
      const reconcile = vi.fn().mockResolvedValue(false);
      const onState = vi.fn();
      const follow = followStream({
        url: "/api/events", signal: new AbortController().signal, onSignal: vi.fn(), onState,
        reconcile, backoff: [10, 20],
      });
      await vi.runAllTimersAsync();
      await follow;
      expect(fetch).toHaveBeenCalledTimes(3);
      expect(reconcile.mock.calls.every(call => call[1] === false)).toBe(true);
      expect(onState).toHaveBeenLastCalledWith("disconnected");
    } finally { vi.useRealTimers(); }
  });

  it("cancels an open reader on unmount without scheduling another connection", async () => {
    const fetch = vi.fn().mockResolvedValue(stream([], true));
    vi.stubGlobal("fetch", fetch);
    const controller = new AbortController();
    const reconcile = vi.fn();
    await followStream({
      url: "/api/events", signal: controller.signal, onSignal: vi.fn(), reconcile,
      onState: state => { if (state === "connected") queueMicrotask(() => controller.abort()); },
    });
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(reconcile).not.toHaveBeenCalled();
  });
});
