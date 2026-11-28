import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { TraceNode } from "../api/client";
import { run, trace } from "../test/fixtures";
import { idleApi, mount, stubApi } from "../test/render";

const root = trace(1, { name: "task_created", type: "task_created" });
const branch = trace(2, { name: "researcher", agent: "researcher", parent_id: root.id });
const model = trace(3, {
  type: "llm_call", name: "generate", parent_id: branch.id, agent: "researcher", status: "error",
  prompt_version: "v2", input: { truncated: true, preview: "Masked address t***@example.invalid" },
  output: { response: "Visible response" }, meta: { cached: true, billable: false },
});
const delivery = trace(4, {
  name: "send_email", type: "tool_call", status: "escalated", parent_id: root.id, agent: "writer",
});
const roots: TraceNode[] = [{ ...root, children: [{ ...branch, children: [model] }, { ...delivery, children: [] }] }];

function mockTrace(events: unknown = roots) {
  stubApi(url => {
    if (url.startsWith("/api/tasks?")) return Response.json([run]);
    if (url === "/api/tasks/" + run.id) return Response.json(run);
    if (url.endsWith("/trace")) return Response.json({ task_id: run.id, roots: events });
    return idleApi(url);
  });
}

it("selects a task, preserves the trace tree and reveals sanitized prompt and response evidence", async () => {
  mockTrace();
  mount("/trace");
  const user = userEvent.setup();
  await user.selectOptions(await screen.findByRole("combobox", { name: "Task" }), await screen.findByRole("option", { name: run.goal }));
  const table = await screen.findByRole("table");
  expect(screen.getByRole("link", { name: "Open run" })).toHaveAttribute("href", "/tasks/" + run.id);
  expect(within(table).getAllByRole("columnheader").map(header => header.textContent)).toEqual(["Name", "Agent", "Status", "Latency", "Tokens", "Cost"]);
  expect(within(table).queryByRole("button", { name: "generate #3 evidence" })).not.toBeInTheDocument();
  await user.click(within(table).getByRole("button", { name: "Expand researcher #2" }));
  expect(within(table).getAllByRole("row").map(row => row.querySelector(".trace-inspect")?.textContent ?? "header"))
    .toEqual(["header", "task created #1 evidence", "researcher #2 evidence", "generate #3 evidence", "send email #4 evidence"]);
  await user.click(within(table).getByRole("button", { name: "generate #3 evidence" }));
  expect(screen.getByText("Prompt")).toBeInTheDocument();
  expect(screen.getByText("Response")).toBeInTheDocument();
  expect(screen.getByText("Truncated by the backend")).toBeInTheDocument();
  expect(screen.getByText("Masked address t***@example.invalid")).toBeInTheDocument();
  expect(screen.getByText(/Visible response/)).toBeInTheDocument();
  expect(screen.getByLabelText("Prompt evidence")).toHaveAttribute("tabindex", "0");
  expect(screen.getByText(/Cached/)).toBeInTheDocument();
});

it("filters by agent and status while preserving ancestor rows and missing measurements", async () => {
  mockTrace([{ ...root, children: [{ ...branch, children: [{ ...model, cost_usd: null, tokens_out: undefined, latency_ms: null }] }, delivery] }]);
  mount("/trace/" + run.id);
  const user = userEvent.setup();
  await user.selectOptions(await screen.findByRole("combobox", { name: "Filter by agent" }), "researcher");
  await user.selectOptions(screen.getByRole("combobox", { name: "Filter by status" }), "error");
  expect(await screen.findByRole("button", { name: "generate #3 evidence" })).toBeInTheDocument();
  expect(screen.getAllByText(/Ancestor/)).toHaveLength(2);
  expect(screen.queryByRole("button", { name: "send email #4 evidence" })).not.toBeInTheDocument();
  const row = screen.getByRole("button", { name: "generate #3 evidence" }).closest("tr")!;
  expect(within(row).getAllByLabelText("Unavailable")).toHaveLength(3);
  await user.selectOptions(screen.getByRole("combobox", { name: "Filter by status" }), "escalated");
  expect(screen.getByText("No matching events")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(within(screen.getByRole("table")).getByText("Escalated")).toBeInTheDocument();
});

it("shows an actionable empty trace state", async () => {
  mockTrace([]);
  mount("/trace/" + run.id);
  expect(await screen.findByText("No trace events yet")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Refresh" })).toBeEnabled();
});
