import { afterEach, describe, expect, it, vi } from "vitest";
import info from "../../../api/examples/info.example.json";
import problem from "../../../api/examples/problem.example.json";
import {
  __resetRequestStatusForTesting,
  readRequestStatus,
} from "../features/connection/requestStatus";
import {
  apiBaseUrl,
  compatible,
  createApi,
  createMemoryWriteApi,
  createRootApi,
  responseError,
} from "./client";

afterEach(() => vi.unstubAllGlobals());

describe("API boundary", () => {
  it("normalizes endpoints and rejects credentials and unsafe schemes", () => {
    expect(apiBaseUrl("", "https://example.test")).toBe(
      "https://example.test/v1",
    );
    expect(() =>
      apiBaseUrl("https://user:pass@example.test", "https://example.test"),
    ).toThrow();
    expect(() =>
      apiBaseUrl("javascript:alert(1)", "https://example.test"),
    ).toThrow();
  });
  it("checks contract versions and capabilities", () => {
    expect(compatible(info)).toBe(true);
    expect(compatible({ ...info, version: "2.0.0" })).toBe(false);
    expect(compatible({ ...info, capabilities: [] })).toBe(false);
  });
  it("extracts problem details", async () => {
    const response = new Response(JSON.stringify(problem), {
      status: 404,
      headers: { "content-type": "application/problem+json" },
    });
    expect((await responseError(response)).problem?.code).toBe(
      "session_not_found",
    );
  });
  it("returns to connection on protected 401", async () => {
    const unauthorized = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(problem), {
          status: 401,
          headers: { "content-type": "application/problem+json" },
        }),
      ),
    );
    await createApi("https://example.test/v1", "token", unauthorized).GET(
      "/sessions",
    );
    expect(unauthorized).toHaveBeenCalledOnce();
  });
  it("keeps background read errors local while honoring active 401 responses", async () => {
    __resetRequestStatusForTesting();
    const unauthorized = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(new Response(null, { status: 500 }))
        .mockResolvedValueOnce(new Response(null, { status: 401 }))
        .mockResolvedValueOnce(new Response(null, { status: 401 })),
    );
    const api = createApi("https://example.test/v1", "token", unauthorized, {
      reportStatus: false,
    });
    await api.GET("/change-plans");
    expect(readRequestStatus()).toBe("unknown");
    const canceled = new AbortController();
    const detached = api.GET("/change-plans", { signal: canceled.signal });
    canceled.abort();
    await detached;
    expect(unauthorized).not.toHaveBeenCalled();
    await api.GET("/change-plans");
    expect(unauthorized).toHaveBeenCalledOnce();
    expect(readRequestStatus()).toBe("unknown");
  });
  it("allows a network failure to be retried explicitly", async () => {
    const request = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("offline"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify(info), {
          headers: { "content-type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", request);
    const client = createApi("https://example.test/v1", "", () => {});
    await expect(client.GET("/info")).rejects.toThrow("offline");
    expect((await client.GET("/info")).data?.implementation).toBe(
      info.implementation,
    );
  });
  it("creates a rooted client for explicit v2 workflow paths", async () => {
    const request = vi
      .fn()
      .mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", request);
    const client = createRootApi("https://example.test/v1", "token", () => {});
    await client.POST(
      "/v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/take",
      {
        params: {
          path: { workspace_id: "w", project_id: "p", card_id: "c" },
        },
        body: { request_id: "request-1" },
      },
    );
    expect(request.mock.calls[0][0].url).toBe(
      "https://example.test/v2/workspaces/w/projects/p/board/cards/c/take",
    );
    expect(() =>
      createRootApi("https://example.test/api", "", () => {}),
    ).toThrow();
  });

  it("routes generated Memory write operations through v2", async () => {
    const request = vi
      .fn()
      .mockResolvedValue(new Response("{}", { status: 201 }));
    vi.stubGlobal("fetch", request);
    const client = createMemoryWriteApi(
      "https://example.test/v1",
      "token",
      () => {},
    );
    await client.POST("/memory/entries", {
      body: { text: "fact", metadata: {} },
    });
    expect(request.mock.calls[0][0].url).toBe(
      "https://example.test/v2/memory/entries",
    );
    expect(request.mock.calls[0][0].headers.get("authorization")).toBe(
      "Bearer token",
    );
    expect(() =>
      createMemoryWriteApi("https://example.test/api", "", () => {}),
    ).toThrow();
  });
});

it.each([
  false,
  true,
])("reads board responses with summaries enabled: %s", async (summaries) => {
  const preview = {
    session_id: "session",
    created_at: "2026-12-27T12:00:00Z",
    available: true,
    title: "Current session title",
    active_turn_id: null,
    waiting_for_user: false,
  };
  const card = {
    id: "card",
    column_id: "backlog",
    title: "Work",
    description: null,
    taker: null,
    ...(summaries ? { session_count: 1, recent_sessions: [preview] } : {}),
  };
  const history = {
    items: [
      {
        launch_id: "launch",
        task_type: "task",
        session_id: preview.session_id,
        created_at: preview.created_at,
        available: true,
        ...(summaries ? preview : {}),
      },
    ],
  };
  const fixture = [
    { project_id: "project", columns: [], transitions: [], cards: [card] },
    card,
    history,
  ];
  const fetch = vi.fn();
  for (const body of fixture) {
    fetch.mockResolvedValueOnce(
      new Response(JSON.stringify(body), {
        headers: { "content-type": "application/json" },
      }),
    );
  }
  vi.stubGlobal("fetch", fetch);
  const api = createApi("https://example.test/v1", "", () => {});
  const path = { workspace_id: "workspace", project_id: "project" };
  const cardPath = { ...path, card_id: "card" };
  const board = await api.GET(
    "/workspaces/{workspace_id}/projects/{project_id}/board",
    {
      params: { path },
    },
  );
  const detail = await api.GET(
    "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}",
    {
      params: { path: cardPath },
    },
  );
  const runs = await api.GET(
    "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/runs",
    {
      params: { path: cardPath },
    },
  );
  expect(board.data?.cards[0].session_count).toBe(summaries ? 1 : undefined);
  expect(detail.data?.recent_sessions).toEqual(
    summaries ? [preview] : undefined,
  );
  expect(runs.data?.items[0].title).toBe(summaries ? preview.title : undefined);
});
