import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { lesson, run } from "../test/fixtures";
import { idleApi, mount, stubApi } from "../test/render";

const another = { ...lesson, id: "memory-2", user_id: "rail owner", text: "Prefer direct train routes." };

it("loads memory by explicit user, searches server-side, and links the source task", async () => {
  const fetcher = stubApi(url => {
    if (!url.startsWith("/api/memories?")) return idleApi(url);
    const params = new URLSearchParams(url.split("?")[1]);
    const memories = [lesson, another].filter(item => item.user_id === params.get("user_id") &&
      item.text.toLowerCase().includes(params.get("q") ?? ""));
    return Response.json(memories);
  });
  mount("/memory");
  expect(await screen.findByText(lesson.text)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Source run/ })).toHaveAttribute("href", "/tasks/" + run.id);
  fireEvent.change(screen.getByRole("textbox", { name: "User ID" }), { target: { value: another.user_id } });
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "direct" } });
  await userEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(await screen.findByText(another.text)).toBeInTheDocument();
  expect(screen.queryByText(lesson.text)).not.toBeInTheDocument();
  expect(fetcher.mock.calls.some(([url]) => url === "/api/memories?user_id=rail+owner&q=direct")).toBe(true);
});

it("deletes an individual memory once and refreshes the authoritative list", async () => {
  let deleted = false;
  const remove = vi.fn();
  stubApi((url, init) => {
    if (url.startsWith("/api/memories?")) return Response.json(deleted ? [] : [lesson]);
    if (url === "/api/memories/" + lesson.id && init?.method === "DELETE") {
      deleted = true;
      remove();
      return new Response(null, { status: 204 });
    }
    return idleApi(url);
  });
  mount("/memory");
  await userEvent.click(await screen.findByRole("button", { name: "Delete approach 1" }));
  const confirm = within(await screen.findByRole("dialog")).getByRole("button", { name: "Confirm delete" });
  act(() => { confirm.click(); confirm.click(); });
  expect(await screen.findByText("No saved memories")).toBeInTheDocument();
  expect(remove).toHaveBeenCalledTimes(1);
});

it("confirms user-scoped bulk deletion, cancels without a request, and does not touch other users", async () => {
  let removed = false;
  const request = vi.fn();
  const fetcher = stubApi((url, init) => {
    if (url === "/api/users/rail%20owner/memories" && init?.method === "DELETE") {
      removed = true;
      request();
      return Response.json({ deleted: 1 });
    }
    if (url.startsWith("/api/memories?")) {
      const user = new URLSearchParams(url.split("?")[1]).get("user_id");
      return Response.json(user === "demo" ? [lesson] : removed ? [] : [another]);
    }
    return idleApi(url);
  });
  const user = userEvent.setup();
  mount("/memory");
  fireEvent.change(await screen.findByRole("textbox", { name: "User ID" }), { target: { value: another.user_id } });
  await user.click(screen.getByRole("button", { name: "Search" }));
  await screen.findByText(another.text);
  const bulk = screen.getByRole("button", { name: "Delete all" });
  await user.click(bulk);
  expect(await screen.findByRole("dialog")).toHaveTextContent("all saved memories for user rail owner");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(bulk).toHaveFocus());
  expect(request).not.toHaveBeenCalled();
  await user.click(bulk);
  await user.click(await screen.findByRole("button", { name: "Confirm delete all" }));
  expect(await screen.findByText("Memories deleted for rail owner.")).toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.change(screen.getByRole("textbox", { name: "User ID" }), { target: { value: "demo" } });
  await user.click(screen.getByRole("button", { name: "Search" }));
  expect(await screen.findByText(lesson.text)).toBeInTheDocument();
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "DELETE").map(([url]) => url)).toEqual(["/api/users/rail%20owner/memories"]);
});

it("keeps destructive request errors in the confirmation and never retries automatically", async () => {
  const remove = vi.fn();
  stubApi((url, init) => {
    if (url.startsWith("/api/memories?")) return Response.json([lesson]);
    if (init?.method === "DELETE") {
      remove();
      return new Response("unavailable", { status: 503 });
    }
    return idleApi(url);
  });
  mount("/memory");
  await userEvent.click(await screen.findByRole("button", { name: "Delete approach 1" }));
  const dialog = await screen.findByRole("dialog");
  await userEvent.click(within(dialog).getByRole("button", { name: "Confirm delete" }));
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("Could not confirm deletion");
  expect(within(dialog).getByRole("button", { name: "Confirm delete" })).toBeDisabled();
  expect(remove).toHaveBeenCalledTimes(1);
});
