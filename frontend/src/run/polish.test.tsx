import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { approval, evidence, run, stream } from "../test/fixtures";
import { idleApi, mount, stubApi } from "../test/render";
import { planLayout } from "./plan-layout";
import { ReportMarkdown } from "./ReportMarkdown";

it("represents every validated plan dependency, including an edge across non-adjacent levels", () => {
  const plan = run.plan!;
  const result = planLayout({ ...plan, subtasks: plan.subtasks.map(step =>
    step.id === "s3" ? { ...step, depends_on: ["s1", "s2", "s1"] } : step) });
  expect(result.edges.map(({ source, target }) => [source, target]))
    .toEqual([["s1", "s2"], ["s1", "s3"], ["s2", "s3"]]);
  expect(result.edges.find(edge => edge.id === "s1-s3")).toMatchObject({ type: "cross-level", data: { trackY: -34 } });
  expect(result.positions.map(({ position }) => position.x)).toEqual([0, 272, 544]);
});

it("labels the exact subtask waiting for approval and pauses review progress stage copy", async () => {
  const task = { ...run, status: "awaiting_approval", result: null, subtasks: run.plan?.subtasks.map(step =>
    ({ ...step, status: step.id === "s3" ? "running" : "done" })) };
  stubApi(url => {
    if (url.startsWith("/api/approvals?")) return Response.json([approval, { ...approval, task_id: "another", subtask_id: "s1" }]);
    if (url.endsWith("/trace")) return Response.json({ task_id: run.id, roots: evidence });
    if (url === "/api/tasks/" + run.id) return Response.json(task);
    return idleApi(url);
  });
  mount("/tasks/" + run.id);
  const canvas = await screen.findByRole("region", { name: "Plan dependency graph" });
  const writer = canvas.querySelector('button[aria-label="Inspect s3, Writer"]');
  const researcher = canvas.querySelector('button[aria-label="Inspect s1, Researcher"]');
  await waitFor(() => expect(writer).toHaveTextContent("Awaiting approval"));
  expect(researcher).toHaveTextContent("Done");
  const stages = screen.getByRole("list", { name: "Run stages" });
  expect(within(stages).getByText("Paused").closest("li")).toHaveTextContent("Review");
  expect(within(stages).queryByText("In progress")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Review approval" })).toHaveAttribute("href", "/approvals/" + approval.id);
});

it("shows terminal stream closure as expected and leaves the global stream active", async () => {
  stubApi(url => {
    if (url === "/api/tasks/" + run.id + "/events") return stream();
    if (url.endsWith("/trace")) return Response.json({ task_id: run.id, roots: [] });
    if (url === "/api/tasks/" + run.id) return Response.json(run);
    if (url.startsWith("/api/tasks?")) return Response.json([run]);
    return idleApi(url);
  });
  mount("/tasks/" + run.id);
  expect(await screen.findByRole("status", { name: "Task event stream ended" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Reconnect to event stream" })).not.toBeInTheDocument();
  await userEvent.click(await screen.findByRole("link", { name: "Back to tasks" }));
  expect(await screen.findByRole("status", { name: "Event stream connected" })).toBeInTheDocument();
});

it("renders Markdown structure while dropping HTML, dangerous URLs, and remote images", () => {
  const { container } = render(<ReportMarkdown text={
    "# Readable report\n\n| Plan | Price |\n| --- | --- |\n| A | 3 USD |\n\n" +
    "<script>alert(1)</script>\n\n[Unsafe](javascript:alert) [Source](https://example.invalid/docs) " +
    "![Offsite](https://example.invalid/pixel.png)"
  } />);
  expect(screen.getByRole("heading", { name: "Readable report" })).toBeInTheDocument();
  expect(screen.getByRole("table")).toHaveTextContent("3 USD");
  expect(container.querySelectorAll("script, img, [onclick]")).toHaveLength(0);
  expect(screen.queryByRole("link", { name: "Unsafe" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Source" })).toHaveAttribute("rel", "noopener noreferrer");
});

it("copies and downloads the original unmodified Markdown including HTML and Unicode", async () => {
  const report = "# Report\r\n\r\nA **literal** comparison — 12 €.\n\n<!-- exact source -->\n";
  stubApi(url => {
    if (url.endsWith("/trace")) return Response.json({ task_id: run.id, roots: [] });
    if (url === "/api/tasks/" + run.id) return Response.json({ ...run, result: report });
    return idleApi(url);
  });
  const user = userEvent.setup();
  const clipboard = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  const createBlobUrl = vi.fn<(blob: Blob) => string>(() => "blob:fixture");
  const linkClick = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  vi.stubGlobal("URL", Object.assign(class extends URL {}, { createObjectURL: createBlobUrl, revokeObjectURL: vi.fn() }));
  try {
    mount("/tasks/" + run.id);
    await user.click(await screen.findByRole("button", { name: "Copy" }));
    expect(clipboard).toHaveBeenCalledExactlyOnceWith(report);
    await user.click(screen.getByRole("button", { name: "Download" }));
    expect(createBlobUrl).toHaveBeenCalledTimes(1);
    const blob = createBlobUrl.mock.calls[0]![0];
    const downloaded = await new Promise(resolve => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.readAsText(blob);
    });
    expect(downloaded).toBe(report);
    expect(linkClick.mock.contexts[0]).toHaveProperty("download", "conductor-report-" + run.id + ".md");
  } finally {
    clipboard.mockRestore();
    linkClick.mockRestore();
  }
});
