import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { summary } from "../test/fixtures";
import { idleApi, mount, stubApi } from "../test/render";
import Analytics from "./Analytics";

beforeEach(() => {
  const measure = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return this.classList.contains("recharts-responsive-container") ? new DOMRect(0, 0, 360, 180) : measure.call(this);
  });
});
afterEach(() => vi.restoreAllMocks());

it("uses returned cohort metrics and chart series, including a measured zero trigger rate", async () => {
  stubApi(url => url.startsWith("/api/analytics/summary") ? Response.json(summary) : idleApi(url));
  mount("/analytics", <Analytics />);
  const cards = await screen.findByRole("region", { name: "Analytics summary" });
  expect(within(cards).getByText("12")).toBeInTheDocument();
  expect(within(cards).getByText("70%")).toBeInTheDocument();
  expect(within(cards).getByText("$0.0042")).toBeInTheDocument();
  expect(within(cards).getByText("25%")).toBeInTheDocument();
  const cost = screen.getByRole("region", { name: "Cost by agent" });
  const escalations = screen.getByRole("region", { name: "Escalations by trigger" });
  await userEvent.click(within(cost).getByText("View data"));
  await userEvent.click(within(escalations).getByText("View data"));
  expect(within(cost).getByText("$0.0021")).toBeVisible();
  expect(within(escalations).getAllByText("0%").some(element => element.tagName === "DD")).toBe(true);
  expect(screen.getByRole("application", { name: "Event latency grouped bar chart" })).toBeInTheDocument();
  expect(screen.getByRole("application", { name: "Daily task counts line chart" })).toBeInTheDocument();
});

it("displays an empty cohort and distinguishes null metrics from measured zero", async () => {
  stubApi(url => url.startsWith("/api/analytics/summary") ? Response.json({
    ...summary, total_tasks: 0, terminal_tasks: 0, success_rate: null, mean_cost_usd_per_task: 0,
    escalation_rate: null, cost_usd_by_agent: {}, escalation_rate_by_trigger: { sensitive_tool: null },
    latency_by_event_type: [], tasks_over_time: [],
  }) : idleApi(url));
  mount("/analytics", <Analytics />);
  const cards = await screen.findByRole("region", { name: "Analytics summary" });
  expect(within(cards).getAllByText("Unavailable")).toHaveLength(2);
  expect(within(cards).getByText("$0.00")).toBeInTheDocument();
  expect(screen.getAllByText("No tasks in this period")).toHaveLength(2);
  expect(screen.getByText("No recorded data for this cohort")).toBeInTheDocument();
});

it("validates the UTC range and requests the documented inclusive from and exclusive to bounds", async () => {
  const requested: URLSearchParams[] = [];
  stubApi(url => {
    if (!url.startsWith("/api/analytics/summary")) return idleApi(url);
    requested.push(new URLSearchParams(url.split("?")[1]));
    return Response.json(summary);
  });
  mount("/analytics", <Analytics />);
  const from = await screen.findByLabelText("From (UTC)");
  const to = screen.getByLabelText("Before (UTC)");
  fireEvent.change(from, { target: { value: "2026-11-27" } });
  fireEvent.change(to, { target: { value: "2026-11-27" } });
  await userEvent.click(screen.getByRole("button", { name: "Apply dates" }));
  expect(screen.getByRole("alert")).toHaveTextContent("end date after the start date");
  expect(requested.every(params => !params.has("to"))).toBe(true);
  fireEvent.change(to, { target: { value: "2026-11-28" } });
  await userEvent.click(screen.getByRole("button", { name: "Apply dates" }));
  expect(requested.at(-1)?.get("from")).toBe("2026-11-27T00:00:00Z");
  expect(requested.at(-1)?.get("to")).toBe("2026-11-28T00:00:00Z");
});

it("renders canonical latency categories, both percentiles, and sample counts including measured zero", async () => {
  stubApi(url => url.startsWith("/api/analytics/summary") ? Response.json(summary) : idleApi(url));
  mount("/analytics", <Analytics />);
  const latency = await screen.findByRole("region", { name: "Latency p50 / p95 by event type" });
  await userEvent.click(within(latency).getByText("View data"));
  expect(within(latency).getAllByRole("columnheader").map(header => header.textContent))
    .toEqual(["Event", "p50 (ms)", "p95 (ms)", "Samples"]);
  const llm = within(latency).getByRole("rowheader", { name: "LLM call" }).closest("tr")!;
  const tool = within(latency).getByRole("rowheader", { name: "Tool call" }).closest("tr")!;
  expect(within(llm).getAllByRole("cell").map(cell => cell.textContent)).toEqual(["24", "41.9", "13"]);
  expect(within(tool).getAllByRole("cell").map(cell => cell.textContent)).toEqual(["0", "0", "1"]);
});

it("lists real day buckets chronologically with the reported zero-activity day", async () => {
  stubApi(url => url.startsWith("/api/analytics/summary") ? Response.json(summary) : idleApi(url));
  mount("/analytics", <Analytics />);
  const volume = await screen.findByRole("region", { name: "Tasks over time" });
  await userEvent.click(within(volume).getByText("View data"));
  expect(within(volume).getAllByRole("rowheader").map(cell => cell.textContent))
    .toEqual(["2026-11-26", "2026-11-27", "2026-11-28"]);
  expect(within(volume).getAllByRole("cell").map(cell => cell.textContent)).toEqual(["7", "0", "5"]);
});

it("distinguishes absent fields from empty latency samples and reported zero", async () => {
  stubApi(url => url.startsWith("/api/analytics/summary") ? Response.json({
    ...summary, latency_by_event_type: [], tasks_over_time: undefined,
  }) : idleApi(url));
  mount("/analytics", <Analytics />);
  const latency = await screen.findByRole("region", { name: "Latency p50 / p95 by event type" });
  expect(within(latency).getByText("No eligible latency samples")).toBeVisible();
  expect(within(latency).queryByRole("application")).not.toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: "Tasks over time" })).getByText("Unavailable")).toBeVisible();
});

it("keeps a sparse wide-range series on the dates returned by the API", async () => {
  stubApi(url => url.startsWith("/api/analytics/summary") ? Response.json({
    ...summary, tasks_over_time: [{ date: "2024-01-01", count: 7 }, { date: "2026-11-28", count: 5 }],
  }) : idleApi(url));
  mount("/analytics", <Analytics />);
  const volume = await screen.findByRole("region", { name: "Tasks over time" });
  expect(within(volume).getByText("Dates without tasks are omitted in this range.")).toBeVisible();
  await userEvent.click(within(volume).getByText("View data"));
  expect(within(volume).getAllByRole("rowheader").map(row => row.textContent)).toEqual(["2024-01-01", "2026-11-28"]);
});

it("updates daily counts, latency, and existing cards together after changing the date filter", async () => {
  stubApi(url => {
    if (!url.startsWith("/api/analytics/summary")) return idleApi(url);
    return Response.json(url.includes("from=") ? {
      ...summary, total_tasks: 2,
      latency_by_event_type: [{ event_type: "tool_call", p50_ms: 5, p95_ms: 5, sample_count: 1 }],
      tasks_over_time: [{ date: "2026-11-29", count: 2 }],
    } : summary);
  });
  mount("/analytics", <Analytics />);
  const from = await screen.findByLabelText("From (UTC)");
  fireEvent.change(from, { target: { value: "2026-11-29" } });
  await userEvent.click(screen.getByRole("button", { name: "Apply dates" }));
  const latency = await screen.findByRole("region", { name: "Latency p50 / p95 by event type" });
  const volume = screen.getByRole("region", { name: "Tasks over time" });
  await userEvent.click(within(latency).getByText("View data"));
  await userEvent.click(within(volume).getByText("View data"));
  expect(within(latency).queryByRole("rowheader", { name: "LLM call" })).not.toBeInTheDocument();
  expect(within(latency).getAllByRole("cell").map(cell => cell.textContent)).toEqual(["5", "5", "1"]);
  expect(within(volume).getByRole("rowheader", { name: "2026-11-29" })).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Analytics summary" })).getByText("2")).toBeVisible();
});
