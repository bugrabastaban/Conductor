import { queryOptions, useQuery } from "@tanstack/react-query";
import { approvalsListKey, getTrace, listApprovals, traceKey, type Approval, type ApprovalStatus } from "./client";
import { flatten, mergeTrace, type RecordedEvent } from "../run/trace";

export function actionable(approval: Pick<Approval, "status" | "level" | "trigger">) {
  return approval.status === "pending" && approval.level !== "notify" && approval.trigger !== "budget_exceeded";
}

export function approvalList(status: ApprovalStatus) {
  return queryOptions({
    queryKey: [...approvalsListKey, status],
    queryFn: async ({ signal }) => (await listApprovals(status, signal)).map(
      ({ id, task_id, subtask_id, status, level, trigger, decision, created_at }) =>
        ({ id, task_id, subtask_id, status, level, trigger, decision, created_at }),
    ),
  });
}

export function useTaskTrace(taskId: string) {
  return useQuery({
    queryKey: traceKey(taskId),
    queryFn: async ({ signal }) => mergeTrace([], flatten((await getTrace(taskId, signal)).roots)),
    structuralSharing: (old, next) => mergeTrace((old as RecordedEvent[] | undefined) ?? [], next as RecordedEvent[]),
    enabled: !!taskId,
  });
}
