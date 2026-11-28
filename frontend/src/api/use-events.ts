import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { analyticsKey, apiPath, approvalsKey, getTask, taskKey, taskPath, tasksKey, traceKey } from "./client";
import { followStream, type Connection } from "./sse";
import { isTerminal, mergeTrace, type RecordedEvent } from "../run/trace";

export function useEvents(taskId?: string) {
  const client = useQueryClient();
  const [connection, setConnection] = useState<Connection>("connecting");
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let approvalsChanged = false;
    const changedTasks = new Set<string>();
    const url = apiPath(taskId ? taskPath(taskId) + "/events" : "/events");
    const scheduleRefresh = () => {
      // Coalesce replay bursts and preserve the authoritative task snapshot.
      if (timer !== undefined) return;
      timer = setTimeout(() => {
        timer = undefined;
        if (taskId) {
          void client.invalidateQueries({ queryKey: taskKey(taskId) });
        } else {
          void client.invalidateQueries({ queryKey: tasksKey });
          void client.invalidateQueries({ queryKey: analyticsKey });
          for (const id of changedTasks) void client.invalidateQueries({ queryKey: taskKey(id) });
          changedTasks.clear();
          if (approvalsChanged) void client.invalidateQueries({ queryKey: approvalsKey });
          approvalsChanged = false;
        }
      }, 150);
    };
    void followStream({
      url, taskId, signal: controller.signal,
      onState: state => {
        setConnection(state);
        if (!taskId && state === "connected") {
          approvalsChanged = true;
          scheduleRefresh();
        }
      },
      onSignal: event => {
        if (event.kind === "trace" && taskId) {
          client.setQueryData<RecordedEvent[]>(traceKey(taskId), previous =>
            mergeTrace(previous ?? [], [{ trace: event.trace, historical: event.historical }]));
          if (event.trace.type === "task_finished" || event.trace.type === "memory_written" ||
              event.trace.type === "review" || event.trace.type === "node" ||
              event.trace.type === "plan_validated") scheduleRefresh();
        } else {
          if (event.kind === "refresh" && !taskId) {
            changedTasks.add(event.taskId);
            if (event.source === "approval") approvalsChanged = true;
          }
          scheduleRefresh();
        }
      },
      reconcile: async (signal, cleanEnd) => {
        scheduleRefresh();
        if (!taskId || !cleanEnd) return false;
        const snapshot = await getTask(taskId, signal);
        if (isTerminal(snapshot.status)) {
          client.setQueryData(taskKey(taskId), snapshot);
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
