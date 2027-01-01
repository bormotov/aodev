// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { openspecKey } from "../openspec/queries";
import { boardKey, boardOpenSpecTasksKey } from "../projects/useProjectBoard";
import { useSessionPanelEvents } from "./useSessionPanelEvents";

const stream = vi.hoisted(() => vi.fn());
vi.mock("../../api/stream", () => ({ streamEvents: stream }));

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: [
    "sessions",
    "projects",
    "project-kanban-board",
    "session-panel",
    "openspec",
  ],
  active_workspace_id: "workspace-a",
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function setup() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const invalidate = vi.spyOn(cache, "invalidateQueries");
  cache.setQueryData(boardKey(connection.baseUrl, "workspace-a", "p1"), {
    project_id: "p1",
    columns: [],
    cards: [],
    transitions: [],
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cache}>{children}</QueryClientProvider>
  );
  renderHook(
    () =>
      useSessionPanelEvents({
        connection,
        sessionId: "s1",
        projectId: "p1",
        enabled: true,
        onUnauthorized: () => {},
      }),
    { wrapper },
  );
  return { cache, invalidate, options: stream.mock.calls[0][0] };
}

it("invalidates the board and session on a board event for this session", async () => {
  const { invalidate, options } = setup();
  const key = boardKey(connection.baseUrl, "workspace-a", "p1");
  await act(async () => {
    options.onFrame({
      event: "board.updated",
      id: "7",
      data: JSON.stringify({
        type: "board.updated",
        session_id: "s1",
        project_id: "p1",
      }),
    });
  });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["session", "s1"] });
});

it("refreshes reverse task links with board events", async () => {
  const { cache, options } = setup();
  const reverse = boardOpenSpecTasksKey(
    connection.baseUrl,
    "workspace-a",
    "p1",
    "add-greeting",
    false,
  );
  cache.setQueryData(reverse, { items: [] });
  await act(async () => {
    options.onFrame({
      event: "board.updated",
      id: "10",
      data: JSON.stringify({
        type: "board.updated",
        session_id: "s1",
        project_id: "p1",
      }),
    });
  });
  expect(cache.getQueryState(reverse)?.isInvalidated).toBe(true);
});

it("invalidates OpenSpec reads on an openspec event for this session", async () => {
  const { invalidate, options } = setup();
  const key = openspecKey(connection.baseUrl, "workspace-a", "p1");
  await act(async () => {
    options.onFrame({
      event: "openspec.updated",
      id: "9",
      data: JSON.stringify({
        type: "openspec.updated",
        session_id: "s1",
        project_id: "p1",
      }),
    });
  });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  expect(invalidate).not.toHaveBeenCalledWith({
    queryKey: boardKey(connection.baseUrl, "workspace-a", "p1"),
  });
  expect(invalidate).not.toHaveBeenCalledWith({
    queryKey: ["session", "s1"],
  });
});

it("ignores another session and refreshes after reconnect and expiry", async () => {
  const { invalidate, options } = setup();
  const key = boardKey(connection.baseUrl, "workspace-a", "p1");
  await act(async () => {
    options.onFrame({
      event: "board.updated",
      id: "8",
      data: JSON.stringify({
        type: "board.updated",
        session_id: "other",
        project_id: "p1",
      }),
    });
  });
  expect(invalidate).not.toHaveBeenCalled();
  await act(async () => options.onOpen());
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["session", "s1"] });
  await expect(options.onExpired()).resolves.toBe("reconnect");
  invalidate.mockClear();
  await act(async () => options.onOpen());
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["session", "s1"] });
});
