import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { summary } from "../test/fixtures";
import { idleApi, mount, stubApi } from "../test/render";
import Analytics from "./Analytics";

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
  expect(within(screen.getByRole("region", { name: "Latency p50 / p95 by event type" })).getByText("Unavailable")).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Tasks over time" })).getByText("Unavailable")).toBeVisible();
});

it("displays an empty cohort and distinguishes null metrics from measured zero", async () => {
  stubApi(url => url.startsWith("/api/analytics/summary") ? Response.json({
    ...summary, total_tasks: 0, terminal_tasks: 0, success_rate: null, mean_cost_usd_per_task: 0,
    escalation_rate: null, cost_usd_by_agent: {}, escalation_rate_by_trigger: { sensitive_tool: null },
  }) : idleApi(url));
  mount("/analytics", <Analytics />);
  const cards = await screen.findByRole("region", { name: "Analytics summary" });
  expect(within(cards).getAllByText("Unavailable")).toHaveLength(2);
  expect(within(cards).getByText("$0.00")).toBeInTheDocument();
  expect(screen.getByText("No tasks in this period")).toBeInTheDocument();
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
