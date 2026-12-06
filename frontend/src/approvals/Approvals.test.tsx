import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { Approval, Resolution } from "../api/client";
import { approval, frame, run, stamp } from "../test/fixtures";
import { idleApi, mount, stubApi } from "../test/render";
import { parseModification } from "./payload";

const detail = "/approvals/" + approval.id;
const replacement = { to: "replacement@example.invalid", subject: "Replacement", body: "Approved text" };

function api(record = approval, submit?: (body: Resolution) => Response | Promise<Response>) {
  let saved = record;
  return stubApi(async (url, init) => {
    if (url === "/api" + detail) {
      if (init?.method !== "POST") return Response.json(saved);
      const body = JSON.parse(String(init.body)) as Resolution;
      if (submit) return submit(body);
      saved = { ...saved, ...body, status: "resolved", resolved_at: stamp };
      return Response.json(saved);
    }
    if (url.startsWith("/api/approvals?")) {
      const status = new URLSearchParams(url.split("?")[1]).get("status");
      return Response.json(status === saved.status ? [saved] : []);
    }
    return idleApi(url);
  });
}

const postCalls = (fetcher: ReturnType<typeof api>) => fetcher.mock.calls.filter(([, init]) => init?.method === "POST");

it("shares the pending queue and sidebar badge, keeping sensitive details on the detail page", async () => {
  api();
  mount("/approvals");
  const row = await screen.findByRole("link", { name: /Sensitive action/ });
  expect(screen.getByLabelText("1 pending approvals")).toBeInTheDocument();
  expect(screen.queryByText(/fixture@example.invalid/)).not.toBeInTheDocument();
  await userEvent.click(row);
  expect(await screen.findByText(approval.reasoning)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open run" })).toHaveAttribute("href", "/tasks/" + run.id);
  expect(screen.getByText(/fixture@example.invalid/)).toBeInTheDocument();
  await userEvent.click(screen.getByText("Related memories (1)"));
  expect(screen.getByText(/published fare table/)).toBeVisible();
});

it.each(["approve", "reject"] as const)("requires explicit confirmation to %s and sends an optional note", async decision => {
  const fetcher = api();
  mount(detail);
  const user = userEvent.setup();
  const note = await screen.findByRole("textbox", { name: /Decision note/ });
  await user.type(note, "Reviewed the details.");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: new RegExp("^" + decision + "$", "i") }));
  const dialog = await screen.findByRole("dialog", { name: "Confirm decision" });
  expect(postCalls(fetcher)).toHaveLength(0);
  await user.click(within(dialog).getByRole("button", { name: "Confirm " + decision }));
  expect(await screen.findByText(new RegExp("Decision: " + decision, "i"))).toBeInTheDocument();
  expect(postCalls(fetcher)).toHaveLength(1);
  expect(postCalls(fetcher)[0]?.[0]).toBe("/api" + detail);
  expect(JSON.parse(String(postCalls(fetcher)[0]?.[1]?.body))).toEqual({ decision, note: "Reviewed the details." });
  expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  await waitFor(() => expect(screen.queryByLabelText("1 pending approvals")).not.toBeInTheDocument());
});

it("keeps the proposal and replacement separate and validates JSON and arguments before modifying", async () => {
  const fetcher = api();
  const user = userEvent.setup();
  mount(detail);
  await user.click(await screen.findByRole("button", { name: "Modify" }));
  const field = screen.getByRole("textbox", { name: "Replacement JSON" });
  expect(JSON.parse(String((field as HTMLTextAreaElement).value))).toMatchObject({ to: "fixture@example.invalid" });
  fireEvent.change(field, { target: { value: "{" } });
  await user.click(screen.getByRole("button", { name: "Review changes" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Enter valid JSON");
  fireEvent.change(field, { target: { value: '{"to":"fixture@example.invalid"}' } });
  await user.click(screen.getByRole("button", { name: "Review changes" }));
  expect(screen.getByRole("alert")).toHaveTextContent("exactly three string fields");
  expect(postCalls(fetcher)).toHaveLength(0);
  fireEvent.change(field, { target: { value: JSON.stringify(replacement) } });
  await user.click(screen.getByRole("button", { name: "Review changes" }));
  const dialog = await screen.findByRole("dialog", { name: "Confirm modification" });
  await waitFor(() => expect(within(dialog).getByText(/replacement@example.invalid/)).toBeVisible());
  await user.click(within(dialog).getByRole("button", { name: "Confirm modify" }));
  expect(await screen.findByText("Approved replacement")).toBeInTheDocument();
  expect(screen.getByText(/fixture@example.invalid/)).toBeInTheDocument();
  expect(postCalls(fetcher)).toHaveLength(1);
  expect(JSON.parse(String(postCalls(fetcher)[0]?.[1]?.body))).toEqual({ decision: "modify", payload: replacement });
});

it("preserves the JSON editor on HTTP 422 and prevents duplicate requests during confirmation", async () => {
  let release!: (value: Response) => void;
  const pending = new Promise<Response>(resolve => { release = resolve; });
  const fetcher = api(approval, () => pending);
  const user = userEvent.setup();
  mount(detail);
  await user.click(await screen.findByRole("button", { name: "Modify" }));
  const draft = JSON.stringify(replacement, null, 2);
  fireEvent.change(screen.getByRole("textbox", { name: "Replacement JSON" }), { target: { value: draft } });
  await user.click(screen.getByRole("button", { name: "Review changes" }));
  const confirm = (await screen.findByRole("button", { name: "Confirm modify" }));
  act(() => { confirm.click(); confirm.click(); });
  await waitFor(() => expect(postCalls(fetcher)).toHaveLength(1));
  release(new Response("invalid_payload", { status: 422 }));
  expect(await screen.findByRole("alert")).toHaveTextContent("server rejected these changes");
  expect(screen.getByRole("textbox", { name: "Replacement JSON" })).toHaveValue(draft);
  expect(postCalls(fetcher)).toHaveLength(1);
});

it("refreshes and explains a stale approval on HTTP 409 without retrying the mutation", async () => {
  let resolved = false;
  const fetcher = stubApi((url, init) => {
    const record = resolved ? { ...approval, status: "resolved", decision: "reject" } : approval;
    if (url === "/api" + detail) {
      if (init?.method !== "POST") return Response.json(record);
      resolved = true;
      return new Response("already_resolved", { status: 409 });
    }
    if (url.startsWith("/api/approvals?")) return Response.json(resolved ? [] : [record]);
    return idleApi(url);
  });
  const user = userEvent.setup();
  mount(detail);
  await user.click(await screen.findByRole("button", { name: "Approve" }));
  await user.click(await screen.findByRole("button", { name: "Confirm approve" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("was already resolved");
  expect(await screen.findByText("Decision: Reject")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  expect(postCalls(fetcher)).toHaveLength(1);
});

it("allows shortcuts away from editable fields, and a shortcut alone never posts", async () => {
  const fetcher = api();
  const user = userEvent.setup();
  mount(detail);
  const textarea = await screen.findByRole("textbox", { name: /Decision note/ });
  await user.click(textarea);
  await user.keyboard("arm");
  expect(textarea).toHaveValue("arm");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.queryByRole("textbox", { name: "Replacement JSON" })).not.toBeInTheDocument();
  fireEvent.keyDown(document.body, { key: "m" });
  const editor = screen.getByRole("textbox", { name: "Replacement JSON" });
  expect(editor).toHaveFocus();
  fireEvent.keyDown(editor, { key: "r" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  fireEvent.keyDown(document.body, { key: "r" });
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  await user.keyboard("{Escape}");
  fireEvent.keyDown(document.body, { key: "a" });
  expect(await screen.findByRole("button", { name: "Confirm approve" })).toBeInTheDocument();
  expect(postCalls(fetcher)).toHaveLength(0);
});

it.each([
  ["low_plan_confidence", "approve_plan", "Low plan confidence", true],
  ["repeated_subtask_failure", "approve_action", "Repeated subtask failure", true],
  ["low_review_score", "approve_action", "Low review score", true],
  ["budget_exceeded", "notify", "Budget notification", false],
] as const)("shows applicable controls for %s", async (trigger, level, title, canAct) => {
  const record: Approval = { ...approval, trigger, level, status: canAct ? "pending" : "resolved" };
  api(record);
  mount(detail + (canAct ? "" : "?view=resolved"));
  expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  for (const name of ["Approve", "Modify", "Reject"]) {
    expect(!!screen.queryByRole("button", { name })).toBe(canAct);
  }
});

it("validates replacement plans and the two JSON string contracts", () => {
  const planRequest: Approval = { ...approval, trigger: "low_plan_confidence" };
  expect(parseModification(planRequest, JSON.stringify(run.plan)).error).toBeUndefined();
  const broken = { ...run.plan, subtasks: run.plan?.subtasks.map(step => ({ ...step, depends_on: [step.id] })) };
  expect(parseModification(planRequest, JSON.stringify(broken)).error).toMatch(/cycles/);
  for (const trigger of ["repeated_subtask_failure", "low_review_score"] as const) {
    const record: Approval = { ...approval, trigger };
    expect(parseModification(record, '"  "').error).toBeDefined();
    expect(parseModification(record, '{"description":"Replace"}').error).toBeDefined();
    expect(parseModification(record, '"Replacement text"')).toEqual({ payload: "Replacement text" });
  }
});

it("refreshes the queue and badge on approval creation and resolution SSE frames", async () => {
  let rows: Approval[] = [];
  let feed!: ReadableStreamDefaultController<Uint8Array>;
  stubApi(url => {
    if (url === "/api/events") return new Response(new ReadableStream({ start(controller) { feed = controller; } }),
      { headers: { "Content-Type": "text/event-stream" } });
    if (url.startsWith("/api/approvals?")) return Response.json(rows);
    return idleApi(url);
  });
  mount("/approvals");
  expect(await screen.findByText("No pending approvals")).toBeInTheDocument();
  const publish = (id: string, status: string) =>
    act(() => feed.enqueue(new TextEncoder().encode(frame(id, "approval", { task_id: run.id, status }))));
  rows = [approval];
  publish("e:81", "pending");
  expect(await screen.findByLabelText("1 pending approvals")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Sensitive action/ })).toBeInTheDocument();
  rows = [];
  publish("e:82", "resolved");
  expect(await screen.findByText("No pending approvals")).toBeInTheDocument();
  expect(screen.queryByLabelText("1 pending approvals")).not.toBeInTheDocument();
});

it("reconciles authoritative pending requests on a global reconnect without any replay frames", async () => {
  let initial!: ReadableStreamDefaultController<Uint8Array>;
  let connections = 0;
  stubApi(url => {
    if (url === "/api/events") {
      connections += 1;
      if (connections === 1) return new Response(new ReadableStream({ start(controller) { initial = controller; } }),
        { headers: { "Content-Type": "text/event-stream" } });
    }
    if (url.startsWith("/api/approvals?")) return Response.json(connections >= 2 ? [approval] : []);
    return idleApi(url);
  });
  mount("/approvals");
  expect(await screen.findByText("No pending approvals")).toBeInTheDocument();
  act(() => initial.close());
  expect(await screen.findByLabelText("1 pending approvals", {}, { timeout: 2500 })).toBeInTheDocument();
  expect(connections).toBe(2);
});
