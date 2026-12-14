// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, createApi } from "../../api/client";
import type { ConnectionInfo } from "../connection/Connection";
import {
  useRelationshipAgents,
  useRelationshipIntegrations,
  useRelationshipProjectSessions,
  useRelationshipProjectSkills,
} from "./useRelationshipCollections";

const connection: ConnectionInfo = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: [
    "agents",
    "subagent-delegation",
    "integrations",
    "projects",
    "sessions",
    "project-skill-catalog",
  ],
  active_workspace_id: "workspace",
};

function setup<T>(
  render: (
    api: ReturnType<typeof createApi>,
    props: {
      info: ConnectionInfo;
      id?: string;
    },
  ) => T,
  info = connection,
  id?: string,
) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const api = createApi(connection.baseUrl, "", vi.fn(), {
    reportStatus: false,
  });
  return renderHook((props) => render(api, props), {
    initialProps: { info, id },
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={cache}>{children}</QueryClientProvider>
    ),
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("reads every agent page on demand and deduplicates by ID", async () => {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    return Response.json(
      url.searchParams.has("cursor")
        ? {
            items: [
              { id: "a", name: "Updated" },
              { id: "b", name: "Second" },
            ],
            next_cursor: null,
          }
        : { items: [{ id: "a", name: "First" }], next_cursor: "next+/=" },
    );
  });
  vi.stubGlobal("fetch", fetch);
  const { result, rerender } = setup((api, { info, id }) =>
    useRelationshipAgents(api, info, "executor", id),
  );
  expect(fetch).not.toHaveBeenCalled();
  rerender({ info: connection, id: "executor" });
  await waitFor(() =>
    expect(result.current.data).toEqual([
      { id: "a", name: "Updated" },
      { id: "b", name: "Second" },
    ]),
  );
  expect(
    fetch.mock.calls.map(([request]) => {
      const url = new URL(request.url);
      return [url.pathname, url.searchParams.get("cursor")];
    }),
  ).toEqual([
    ["/v1/agents", null],
    ["/v1/agents", "next+/="],
  ]);
});

it("skips unsupported relationships on a saved selection", () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  const { result } = setup(
    (api, { info, id }) => [
      useRelationshipAgents(api, info, "executor", id),
      useRelationshipIntegrations(api, info, id),
      useRelationshipProjectSessions(api, info, id),
      useRelationshipProjectSkills(api, info, id),
    ],
    { ...connection, capabilities: ["agents", "sessions"] },
    "saved",
  );
  expect(result.current.map((query) => query.fetchStatus)).toEqual([
    "idle",
    "idle",
    "idle",
    "idle",
  ]);
  expect(fetch).not.toHaveBeenCalled();
});

it("reads the complete integrations collection only for a saved Skill", async () => {
  const fetch = vi.fn(async (_request: Request) =>
    Response.json([
      { id: "a", skill_id: "skill" },
      { id: "a", skill_id: "skill" },
      { id: "b", skill_id: null },
    ]),
  );
  vi.stubGlobal("fetch", fetch);
  const { result, rerender } = setup((api, { info, id }) =>
    useRelationshipIntegrations(api, info, id),
  );
  expect(fetch).not.toHaveBeenCalled();
  rerender({ info: connection, id: "skill" });
  await waitFor(() =>
    expect(result.current.data?.map(({ id }) => id)).toEqual(["a", "b"]),
  );
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0][0].url).toBe(
    "https://example.test/v1/integrations",
  );
});

it("clears earlier results and cancels reads when the selection changes", async () => {
  let resolveLate = (_response: Response) => {};
  const late = new Promise<Response>((resolve) => {
    resolveLate = resolve;
  });
  const fetch = vi.fn(async (request: Request) => {
    const project = new URL(request.url).searchParams.get("project_id");
    if (project === "second") return late;
    return Response.json({ items: [{ id: project }], next_cursor: null });
  });
  vi.stubGlobal("fetch", fetch);
  const { result, rerender } = setup(
    (api, { info, id }) => useRelationshipProjectSessions(api, info, id),
    connection,
    "first",
  );
  await waitFor(() => expect(result.current.data?.[0]?.id).toBe("first"));
  rerender({ info: connection, id: "second" });
  expect(result.current.data).toBeUndefined();
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  rerender({ info: connection, id: "third" });
  expect(fetch.mock.calls[1][0].signal.aborted).toBe(true);
  await waitFor(() => expect(result.current.data?.[0]?.id).toBe("third"));
  await act(async () => {
    resolveLate(Response.json({ items: [{ id: "late" }], next_cursor: null }));
    await late;
  });
  expect(result.current.data?.[0]?.id).toBe("third");
});

it("keeps a failed collection empty while the other project collection loads", async () => {
  let resolveFailure = (_response: Response) => {};
  const failure = new Promise<Response>((resolve) => {
    resolveFailure = resolve;
  });
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/skill-catalog")) {
      return Response.json({ items: [{ id: "skill" }], next_cursor: null });
    }
    if (url.searchParams.has("cursor")) return failure;
    return Response.json({
      items: [{ id: "session" }],
      next_cursor: "next",
    });
  });
  vi.stubGlobal("fetch", fetch);
  const { result } = setup(
    (api, { info, id }) => ({
      sessions: useRelationshipProjectSessions(api, info, id),
      skills: useRelationshipProjectSkills(api, info, id),
    }),
    connection,
    "project",
  );
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
  expect(result.current.sessions.data).toBeUndefined();
  resolveFailure(Response.json({}, { status: 500 }));
  await waitFor(() =>
    expect(result.current.sessions.error).toBeInstanceOf(ApiError),
  );
  expect(result.current.sessions.data).toBeUndefined();
  expect(result.current.skills.data).toEqual([{ id: "skill" }]);
  expect(
    fetch.mock.calls.map(([request]) =>
      new URL(request.url).searchParams.get("project_id"),
    ),
  ).toEqual(["project", "project", "project"]);
});
