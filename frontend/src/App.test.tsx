import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { taskGoalError } from "./Tasks";
import { statusLabel } from "./ui";
import { evidence, firstStep, frame, run, stream, trace } from "./test/fixtures";
import { mount } from "./test/render";

it("maps task and subtask statuses to visible English text", () => {
  expect(statusLabel("awaiting_approval")).toBe("Awaiting approval");
  expect(statusLabel("in_review")).toBe("In review");
  expect(statusLabel("skipped")).toBe("Skipped");
  expect(statusLabel("rejected")).toBe("Rejected");
});

it("validates the goal contract including Unicode code points", () => {
  expect(taskGoalError(" short ")).toMatch(/at least 10/);
  expect(taskGoalError("x".repeat(2001))).toMatch(/2,000/);
  expect(taskGoalError("🙂".repeat(2000))).toBeUndefined();
});

it("renders the task list and requests the next server page by last ID", async () => {
  const requests: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    requests.push(url);
    if (url.endsWith("/events")) return stream([], true);
    if (url.startsWith("/api/approvals?")) return Response.json([]);
    if (url.includes("cursor=rail-19")) return Response.json([{ ...run, id: "last", goal: "Last task" }]);
    return Response.json(Array.from({ length: 20 }, (_, idx) => ({ ...run, id: "rail-" + idx })));
  }));
  mount("/tasks");
  expect(await screen.findByRole("heading", { name: "Tasks" })).toBeInTheDocument();
  expect(await screen.findAllByRole("link", { name: run.goal })).toHaveLength(20);
  await userEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByRole("link", { name: "Last task" })).toBeInTheDocument();
  expect(requests.some(url => url.includes("cursor=rail-19"))).toBe(true);
});

it("shows task loading, a retryable error, and the empty state", async () => {
  let resolveFirst: (response: Response) => void = () => undefined;
  const first = new Promise<Response>(resolve => { resolveFirst = resolve; });
  vi.stubGlobal("fetch", vi.fn()
    .mockImplementation((url: string) => url.endsWith("/events") ? Promise.resolve(stream([], true)) :
      url.startsWith("/api/approvals?") ? Promise.resolve(Response.json([])) : first));
  mount("/tasks");
  expect(screen.getByRole("status", { name: "Loading task runs" })).toBeInTheDocument();
  resolveFirst(new Response("offline", { status: 503 }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not load tasks");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => Response.json([])));
  await userEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No tasks yet")).toBeInTheDocument();
});

it("validates task creation, prevents duplicate requests and navigates to the new run", async () => {
  const submitted: unknown[] = [];
  let finish: (response: Response) => void = () => undefined;
  const pending = new Promise<Response>(resolve => { finish = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/events")) return stream([], true);
    if (url.startsWith("/api/approvals?")) return Response.json([]);
    if (init?.method === "POST") {
      submitted.push(JSON.parse(String(init.body)));
      return pending;
    }
    if (url.endsWith("/trace")) return Response.json({ task_id: run.id, roots: evidence });
    if (url.includes("/tasks?")) return Response.json([]);
    return Response.json(run);
  }));
  mount("/tasks");
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "New task" }));
  const dialog = await screen.findByRole("dialog", { name: "New task" });
  const create = within(dialog).getByRole("button", { name: "Create task" });
  await user.click(create);
  expect(within(dialog).getByText(/at least 10/)).toBeVisible();
  expect(submitted).toHaveLength(0);
  await user.click(within(dialog).getByRole("button", { name: "Rail pass recommendation" }));
  await user.click(within(dialog).getByRole("checkbox", { name: /Use memory/ }));
  const form = create.closest("form")!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  await waitFor(() => expect(submitted).toHaveLength(1));
  expect(submitted[0]).toMatchObject({ use_memory: false, goal: expect.stringContaining("Silver Rail") });
  finish(Response.json(run, { status: 201 }));
  expect(await screen.findByRole("heading", { name: run.goal })).toBeInTheDocument();
});

it("smoke renders the run, safely displays evidence and shows the published report", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("/events")) return stream([], true);
    if (url.startsWith("/api/approvals?")) return Response.json([]);
    if (url.endsWith("/trace")) return Response.json({ task_id: run.id, roots: evidence });
    return Response.json(run);
  }));
  mount("/tasks/" + run.id);
  expect(await screen.findByRole("heading", { name: run.goal })).toBeInTheDocument();
  expect(await screen.findByRole("region", { name: "Plan dependency graph" })).toBeInTheDocument();
  await userEvent.click(await screen.findByRole("button", { name: /Review accepted/ }));
  const drawer = await screen.findByRole("dialog", { name: "Inspect s1" });
  expect(within(drawer).getByText("Truncated by the backend")).toBeVisible();
  expect(within(drawer).getByText("Fixture source t***@example.com")).toBeVisible();
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Silver Rail", level: 3 })).toBeInTheDocument();
  expect(screen.queryByText(/<img src=x/)).not.toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
  expect(screen.getByRole("button", { name: "Download" })).toBeVisible();
});

it("shows the paused state with no graph or report and a retry for failed trace reads", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("/events")) return stream([], true);
    if (url.startsWith("/api/approvals?")) return Response.json([]);
    if (url.endsWith("/trace")) return new Response("offline", { status: 503 });
    return Response.json({ ...run, plan: null, result: null, status: "awaiting_approval" });
  }));
  mount("/tasks/" + run.id);
  expect(await screen.findByText("Waiting for a plan")).toBeInTheDocument();
  expect(await screen.findByText("Could not load events")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(screen.getByText(/waiting for a decision/)).toBeInTheDocument();
});

it("updates a live node from trace evidence while keeping terminal snapshot status authoritative", async () => {
  let feed: ReadableStreamDefaultController<Uint8Array>;
  const events = new Response(new ReadableStream<Uint8Array>({
    start(controller) { feed = controller; },
  }), { headers: { "Content-Type": "text/event-stream" } });
  let snapshot = { ...run, status: "running", subtasks: [{ ...firstStep, status: "pending" }], result: null };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url === "/api/events") return stream([], true);
    if (url.endsWith("/events")) return events;
    if (url.startsWith("/api/approvals?")) return Response.json([]);
    if (url.endsWith("/trace")) return Response.json({ task_id: run.id, roots: [] });
    return Response.json(snapshot);
  }));
  mount("/tasks/" + run.id);
  const graph = await screen.findByRole("region", { name: "Plan dependency graph" });
  const node = graph.querySelector('button[aria-label="Inspect s1, Researcher"]');
  expect(node).toHaveTextContent("Pending");
  const publish = (id: string, event: string, data: unknown) =>
    act(() => feed.enqueue(new TextEncoder().encode(frame(id, event, data))));
  publish("e:13", "trace", trace(2, {
    name: "researcher", agent: "researcher", meta: { subtask_id: "s1", phase: "started", attempt: 1 },
  }));
  await waitFor(() => expect(node).toHaveTextContent("Running"));
  publish("e:14", "trace", trace(3, {
    name: "researcher", parent_id: "trace-2", meta: { subtask_id: "s1", phase: "finished" },
  }));
  publish("e:15", "trace", trace(4, {
    name: "reviewer", agent: "reviewer", meta: { subtask_id: "s1", phase: "started", attempt: 1 },
  }));
  await waitFor(() => expect(node).toHaveTextContent("In review"));
  snapshot = { ...snapshot, status: "completed", subtasks: [{ ...firstStep, status: "done" }] };
  publish("e:16", "status", { task_id: run.id, status: "completed" });
  publish("e:12", "status", { task_id: run.id, status: "planning" });
  await waitFor(() => expect(node).toHaveTextContent("Done"));
  expect(screen.getAllByText("researcher started")).toHaveLength(1);
});
