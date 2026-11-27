import type { components, paths } from "./schema";

export type Task = components["schemas"]["Task"];
export type GoalInput = components["schemas"]["TaskCreate"];
export type TaskStatus = components["schemas"]["TaskStatus"];
export type Subtask = components["schemas"]["Subtask"];
export type SubtaskStatus = components["schemas"]["SubtaskStatus"];
export type TraceNode = components["schemas"]["TraceNode"];
export type Trace = Omit<TraceNode, "children">;
export type TraceTree = components["schemas"]["TraceTree"];
type TaskFilters = paths["/tasks"]["get"]["parameters"]["query"];

export const tasksKey = ["tasks"] as const;
export const taskKey = (id: string) => ["task", id] as const;
export const traceKey = (id: string) => ["trace", id] as const;
export const taskPath = (id: string) => "/tasks/" + encodeURIComponent(id);
export const apiPath = (path: string) => "/api" + path;

export class ApiError extends Error {
  constructor(readonly status: number) {
    super(status === 404 ? "This task could not be found." : "The server could not complete the request.");
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiPath(path), init);
  if (!response.ok) throw new ApiError(response.status);
  return response.json() as Promise<T>;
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
  request<Task>("/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
