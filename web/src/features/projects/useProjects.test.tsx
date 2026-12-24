// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { createApi } from "../../api/client";
import type { ConnectionInfo } from "../connection/Connection";
import { useProject, useProjects } from "./useProjects";

const connection: ConnectionInfo = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: ["projects"],
  active_workspace_id: "w1",
};

function project(workspace_id: string, id: string, name = id) {
  return { workspace_id, id, name, directory: null };
}

function setup(initialProps = connection) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const api = createApi(connection.baseUrl, "", vi.fn());
  return renderHook(
    (info) => ({
      list: useProjects(api, info),
      detail: useProject(api, info, "p1"),
    }),
    {
      initialProps,
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={cache}>{children}</QueryClientProvider>
      ),
    },
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("forwards workspace IDs, project IDs and opaque cursors and deduplicates list rows", async () => {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/p1"))
      return Response.json(project("w1", "p1", "Detail"));
    return Response.json(
      url.searchParams.has("cursor")
        ? {
            items: [project("w1", "p1", "Updated"), project("w1", "p2")],
            next_cursor: null,
          }
        : { items: [project("w1", "p1")], next_cursor: "next_page-1" },
    );
  });
  vi.stubGlobal("fetch", fetch);
  const { result } = setup();
  await waitFor(() => expect(result.current.detail.data?.name).toBe("Detail"));
  await waitFor(() => expect(result.current.list.projects).toHaveLength(1));
  await act(async () => {
    await result.current.list.query.fetchNextPage();
  });
  await waitFor(() =>
    expect(result.current.list.projects.map(({ name }) => name)).toEqual([
      "p2",
      "Updated",
    ]),
  );
  expect(fetch.mock.calls.map(([request]) => request.url)).toEqual(
    expect.arrayContaining([
      "https://example.test/v1/workspaces/w1/projects",
      "https://example.test/v1/workspaces/w1/projects/p1",
      "https://example.test/v1/workspaces/w1/projects?cursor=next_page-1",
    ]),
  );
});

it("isolates cached and late results across workspaces and capability changes", async () => {
  let respondLate: (response: Response) => void = () => {};
  const lateResponse = new Promise<Response>((resolve) => {
    respondLate = resolve;
  });
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const workspace = url.pathname.split("/")[3];
    if (url.searchParams.has("cursor")) return lateResponse;
    const item = project(workspace, "p1", workspace);
    return Response.json(
      url.pathname.endsWith("/p1")
        ? item
        : { items: [item], next_cursor: workspace === "w1" ? "next" : null },
    );
  });
  vi.stubGlobal("fetch", fetch);
  const { result, rerender } = setup({
    ...connection,
    active_workspace_id: null,
  });
  expect(fetch).not.toHaveBeenCalled();
  rerender(connection);
  await waitFor(() => expect(result.current.list.projects[0]?.name).toBe("w1"));
  await waitFor(() => expect(result.current.detail.data?.name).toBe("w1"));
  act(() => {
    void result.current.list.query.fetchNextPage();
  });
  await waitFor(() =>
    expect(fetch).toHaveBeenCalledWith(
      expect.objectContaining({
        url: "https://example.test/v1/workspaces/w1/projects?cursor=next",
      }),
      undefined,
    ),
  );
  rerender({ ...connection, active_workspace_id: "w2" });
  expect(result.current.list.projects).toEqual([]);
  expect(result.current.detail.data).toBeUndefined();
  await act(async () => {
    respondLate(
      Response.json({ items: [project("w1", "late")], next_cursor: null }),
    );
  });
  await waitFor(() =>
    expect(result.current.list.projects.map(({ name }) => name)).toEqual([
      "w2",
    ]),
  );
  await waitFor(() => expect(result.current.detail.data?.name).toBe("w2"));
  const count = fetch.mock.calls.length;
  rerender({ ...connection, active_workspace_id: "w2", capabilities: [] });
  expect(result.current.list.projects).toEqual([]);
  expect(result.current.detail.data).toBeUndefined();
  expect(fetch).toHaveBeenCalledTimes(count);
});

it("requests name order on every page and resets the cursor when the capability changes", async () => {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/p1")) return Response.json(project("w1", "p1"));
    return Response.json(
      url.searchParams.has("cursor")
        ? { items: [project("w1", "p2", "Apple")], next_cursor: null }
        : { items: [project("w1", "p1", "Tool 10")], next_cursor: "next" },
    );
  });
  vi.stubGlobal("fetch", fetch);
  const { result, rerender } = setup();
  await waitFor(() => expect(result.current.list.projects).toHaveLength(1));
  rerender({ ...connection, capabilities: ["projects", "catalog-name-sort"] });
  await waitFor(() =>
    expect(
      fetch.mock.calls.some(
        ([request]) => new URL(request.url).searchParams.get("sort") === "name",
      ),
    ).toBe(true),
  );
  await waitFor(() => expect(result.current.list.query.isSuccess).toBe(true));
  await act(async () => {
    await result.current.list.query.fetchNextPage();
  });
  await waitFor(() =>
    expect(result.current.list.projects.map(({ name }) => name)).toEqual([
      "Apple",
      "Tool 10",
    ]),
  );
  const queries = fetch.mock.calls.map(
    ([request]) => new URL(request.url).searchParams,
  );
  expect(
    queries.some(
      (params) =>
        params.get("sort") === "name" && params.get("cursor") === "next",
    ),
  ).toBe(true);
});
