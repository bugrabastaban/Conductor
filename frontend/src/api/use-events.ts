import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiPath, getTask, taskKey, taskPath, tasksKey, traceKey } from "./client";
import { followStream, type Connection } from "./sse";
import { isTerminal, mergeTrace, type RecordedEvent } from "../run/trace";

export function useEvents(taskId?: string) {
  const client = useQueryClient();
  const [connection, setConnection] = useState<Connection>("connecting");
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const url = apiPath(taskId ? taskPath(taskId) + "/events" : "/events");
    const scheduleRefresh = () => {
      // Coalesce replay bursts and preserve the authoritative task snapshot.
      if (timer !== undefined) return;
      timer = setTimeout(() => {
        timer = undefined;
        void client.invalidateQueries({ queryKey: taskId ? taskKey(taskId) : tasksKey });
      }, 150);
    };
    void followStream({
      url, taskId, signal: controller.signal, onState: setConnection,
      onSignal: event => {
        if (event.kind === "trace" && taskId) {
          client.setQueryData<RecordedEvent[]>(traceKey(taskId), previous =>
            mergeTrace(previous ?? [], [{ trace: event.trace, historical: event.historical }]));
          if (event.trace.type === "task_finished" || event.trace.type === "memory_written" ||
              event.trace.type === "review" || event.trace.type === "node" ||
              event.trace.type === "plan_validated") scheduleRefresh();
        } else {
          if (event.kind === "refresh" && !taskId) {
            void client.invalidateQueries({ queryKey: taskKey(event.taskId), refetchType: "none" });
          }
          scheduleRefresh();
        }
      },
      reconcile: async (signal, cleanEnd) => {
        scheduleRefresh();
        if (!taskId || !cleanEnd) return false;
        const snapshot = await getTask(taskId, signal);
        if (isTerminal(snapshot.status)) {
          void client.invalidateQueries({ queryKey: traceKey(taskId) });
          return true;
        }
        return false;
      },
    });
    return () => {
      controller.abort();
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [client, taskId, generation]);

  return { connection, reconnect: () => setGeneration(value => value + 1) };
}
