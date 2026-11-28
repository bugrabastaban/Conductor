import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { vi } from "vitest";
import { App } from "../App";
import { stream } from "./fixtures";

export function mount(path: string, view: ReactNode = <App />) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[path]}>{view}</MemoryRouter>
  </QueryClientProvider>);
}

export function stubApi(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => handler(url, init));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

export function idleApi(url: string) {
  if (url.endsWith("/events")) return stream([], true);
  if (url.startsWith("/api/approvals?")) return Response.json([]);
  return new Response("Missing mock", { status: 404 });
}
