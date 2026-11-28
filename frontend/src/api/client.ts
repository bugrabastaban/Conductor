import type { components, paths } from "./schema";

export type Task = components["schemas"]["Task"];
export type GoalInput = components["schemas"]["TaskCreate"];
export type TaskStatus = components["schemas"]["TaskStatus"];
export type Subtask = components["schemas"]["Subtask"];
export type SubtaskStatus = components["schemas"]["SubtaskStatus"];
export type TraceNode = components["schemas"]["TraceNode"];
export type Trace = Omit<TraceNode, "children">;
export type TraceTree = components["schemas"]["TraceTree"];
export type Approval = components["schemas"]["Approval"];
export type ApprovalStatus = components["schemas"]["ApprovalStatus"];
export type Resolution = components["schemas"]["Resolution"];
export type Memory = components["schemas"]["Memory"];
export type AnalyticsSummary = components["schemas"]["AnalyticsSummary"];
export type JsonValue = components["schemas"]["JsonValue"];
type TaskFilters = paths["/tasks"]["get"]["parameters"]["query"];
export type AnalyticsBounds = NonNullable<paths["/analytics/summary"]["get"]["parameters"]["query"]>;

export const tasksKey = ["tasks"] as const;
export const taskKey = (id: string) => ["task", id] as const;
export const traceKey = (id: string) => ["trace", id] as const;
export const approvalsKey = ["approvals"] as const;
export const approvalsListKey = ["approvals", "list"] as const;
export const approvalKey = (id: string) => ["approvals", "detail", id] as const;
export const analyticsKey = ["analytics"] as const;
export const memoriesKey = ["memories"] as const;
export const taskPath = (id: string) => "/tasks/" + encodeURIComponent(id);
const approvalPath = (id: string) => "/approvals/" + encodeURIComponent(id);
export const apiPath = (path: string) => "/api" + path;

export class ApiError extends Error {
  constructor(readonly status: number) {
    super(status === 404 ? "The requested record could not be found." : "The server could not complete the request.");
  }
}

async function checkedFetch(path: string, init?: RequestInit) {
  const response = await fetch(apiPath(path), init);
  if (!response.ok) throw new ApiError(response.status);
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return (await checkedFetch(path, init)).json() as Promise<T>;
}

function post(body: GoalInput | Resolution): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export function listTasks(filters: NonNullable<TaskFilters>, signal: AbortSignal) {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.cursor) params.set("cursor", filters.cursor);
  if (filters.limit) params.set("limit", String(filters.limit));
  return request<Task[]>("/tasks?" + params, { signal });
}

export const getTask = (id: string, signal?: AbortSignal) => request<Task>(taskPath(id), { signal });
export const getTrace = (id: string, signal: AbortSignal) =>
  request<TraceTree>(taskPath(id) + "/trace", { signal });
export const createTask = (body: GoalInput) =>
  request<Task>("/tasks", post(body));

export const listApprovals = (status: ApprovalStatus, signal: AbortSignal) =>
  request<Approval[]>("/approvals?" + new URLSearchParams({ status }), { signal, cache: "no-store" });
export const getApproval = (id: string, signal: AbortSignal) =>
  request<Approval>(approvalPath(id), { signal, cache: "no-store" });
export const resolveApproval = (id: string, body: Resolution) => request<Approval>(approvalPath(id), post(body));
export function getAnalytics(bounds: AnalyticsBounds, signal: AbortSignal) {
  const params = new URLSearchParams();
  if (bounds.from) params.set("from", bounds.from);
  if (bounds.to) params.set("to", bounds.to);
  return request<AnalyticsSummary>("/analytics/summary?" + params, { signal });
}
export const getMemories = (user: string, search: string, signal: AbortSignal) =>
  request<Memory[]>("/memories?" + new URLSearchParams({ user_id: user, ...(search ? { q: search } : {}) }), { signal });
export const deleteMemory = (id: string) => checkedFetch("/memories/" + encodeURIComponent(id), { method: "DELETE" });
export const deleteUserMemories = (user: string) =>
  checkedFetch("/users/" + encodeURIComponent(user) + "/memories", { method: "DELETE" });
