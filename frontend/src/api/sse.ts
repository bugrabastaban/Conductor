import { createParser, type EventSourceMessage } from "eventsource-parser";
import type { Trace } from "./client";

export type Connection = "connecting" | "connected" | "reconnecting" | "disconnected" | "finished";
export type Signal =
  | { kind: "trace"; trace: Trace; historical: boolean }
  | { kind: "refresh"; taskId: string; source: "status" | "approval" };

type Cursor = { phase: "h" | "e"; offset: number; part: number };

function cursor(id: string): Cursor | undefined {
  const journal = /^e:(\d{1,10})$/.exec(id);
  if (journal) return { phase: "e", offset: Number(journal[1]), part: 0 };
  const history = /^h:(\d{1,10}):([01])$/.exec(id);
  if (history) return { phase: "h", offset: Number(history[1]), part: Number(history[2]) };
}

function after(previous: Cursor | undefined, next: Cursor) {
  if (!previous) return true;
  if (previous.phase !== next.phase) return next.phase === "e";
  return next.offset > previous.offset || (next.offset === previous.offset && next.part > previous.part);
}

function object(data: unknown): data is Record<string, unknown> {
  return !!data && typeof data === "object" && !Array.isArray(data);
}

const traceTypes = new Set<Trace["type"]>([
  "task_created", "memory_retrieved", "plan_created", "plan_validated", "node", "llm_call",
  "tool_call", "review", "approval_requested", "approval_resolved", "memory_written", "task_finished", "error",
]);

function isTrace(data: Record<string, unknown>): data is Record<string, unknown> & Trace {
  return typeof data.id === "string" && typeof data.seq === "number" &&
    Number.isSafeInteger(data.seq) && typeof data.ts === "string" &&
    typeof data.name === "string" && typeof data.type === "string" &&
    traceTypes.has(data.type as Trace["type"]) &&
    (data.status === "ok" || data.status === "warning" || data.status === "error" || data.status === "escalated") &&
    object(data.meta);
}

export function streamCursor(taskId: string | undefined, emit: (event: Signal) => void) {
  let lastId: string | undefined;
  let position: Cursor | undefined;
  return {
    get id() { return lastId; },
    receive(frame: EventSourceMessage) {
      const next = frame.id ? cursor(frame.id) : undefined;
      if (!next || (!taskId && next.phase === "h") || !after(position, next)) return;
      let data: unknown;
      try {
        data = JSON.parse(frame.data);
      } catch {
        return;
      }
      if (!object(data) || typeof data.task_id !== "string" || (taskId && data.task_id !== taskId)) return;
      let signal: Signal;
      if (frame.event === "trace" && taskId && isTrace(data)) {
        signal = { kind: "trace", trace: data, historical: next.phase === "h" };
      } else if (frame.event === "status" || frame.event === "approval") {
        signal = { kind: "refresh", taskId: data.task_id, source: frame.event };
      } else {
        return;
      }
      position = next;
      lastId = frame.id;
      emit(signal);
    },
  };
}

function delay(ms: number, signal: AbortSignal) {
  if (signal.aborted) return Promise.resolve();
  return new Promise<void>(resolve => {
    function done() {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    }
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", done, { once: true });
  });
}

type StreamOptions = {
  url: string;
  taskId?: string;
  signal: AbortSignal;
  onSignal: (event: Signal) => void;
  onState: (state: Connection) => void;
  reconcile: (signal: AbortSignal, cleanEnd: boolean) => Promise<boolean>;
  backoff?: readonly number[];
};

const DEFAULT_BACKOFF = [500, 1000, 2000, 4000];

export async function followStream(options: StreamOptions) {
  const { url, taskId, signal, onSignal, onState, reconcile, backoff = DEFAULT_BACKOFF } = options;
  const events = streamCursor(taskId, onSignal);
  let retries = 0;
  onState("connecting");
  while (!signal.aborted) {
    let openedAt: number | undefined;
    let cleanEnd = false;
    try {
      const headers = new Headers({ Accept: "text/event-stream" });
      if (events.id) headers.set("Last-Event-ID", events.id);
      const response = await fetch(url, { signal, headers, cache: "no-store" });
      if (signal.aborted) return;
      if (response.status === 404 || response.status === 422) {
        onState("disconnected");
        return;
      }
      if (!response.ok || !response.body || !response.headers.get("Content-Type")?.startsWith("text/event-stream")) {
        await response.body?.cancel();
        throw new Error("Invalid event stream");
      }
      openedAt = performance.now();
      onState("connected");
      const parser = createParser({ onEvent: events.receive, maxBufferSize: 65_536 });
      const decoder = new TextDecoder();
      const reader = response.body.getReader();
      const stop = () => { void reader.cancel().catch(() => undefined); };
      signal.addEventListener("abort", stop, { once: true });
      try {
        while (!signal.aborted) {
          const chunk = await reader.read();
          if (signal.aborted) break;
          if (chunk.done) { cleanEnd = true; break; }
          parser.feed(decoder.decode(chunk.value, { stream: true }));
        }
        if (!signal.aborted) parser.feed(decoder.decode());
      } finally {
        signal.removeEventListener("abort", stop);
        await reader.cancel().catch(() => undefined);
        reader.releaseLock();
      }
    } catch {
      if (signal.aborted) return;
    }
    if (signal.aborted) return;
    // A quiet but healthy connection can stay open for a long-running task or approval.
    if (openedAt !== undefined && performance.now() - openedAt >= 30_000) retries = 0;
    const terminal = await reconcile(signal, cleanEnd).catch(() => false);
    if (signal.aborted) return;
    if (terminal) {
      onState("finished");
      return;
    }
    if (retries >= backoff.length) {
      onState("disconnected");
      return;
    }
    onState("reconnecting");
    await delay(backoff[retries] ?? 4000, signal);
    retries += 1;
  }
}
