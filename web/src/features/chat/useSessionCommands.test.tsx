// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { createApi } from "../../api/client";
import type { StreamOptions } from "../../api/stream";
import {
  type CommandInvocation,
  useSessionCommands,
} from "./useSessionCommands";

const stream = vi.hoisted(() =>
  vi.fn<(options: StreamOptions) => Promise<void>>(),
);
vi.mock("../../api/stream", () => ({ streamEvents: stream }));

const connection = {
  baseUrl: "http://localhost/v1",
  token: "test",
  implementation: "test",
  version: "1",
  capabilities: ["session-commands"],
};
const receipt = {
  invocation_id: "action",
  name: "compact",
  kind: "system",
  source: "system",
} as const;
const running = {
  ...receipt,
  session_id: "s1",
  created_at: "2026-12-05T12:00:00Z",
  status: "running",
} as const;
const done = {
  ...running,
  status: "done",
  result: { code: "unavailable", detail: "Result unavailable." },
} as const;
const unauthorized = () => {};

function fixture(get: ReturnType<typeof vi.fn>) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cache}>{children}</QueryClientProvider>
  );
  const api = { GET: get } as unknown as ReturnType<typeof createApi>;
  return renderHook(
    ({ sessionId }) =>
      useSessionCommands({
        api,
        connection,
        sessionId,
        enabled: true,
        onUnauthorized: unauthorized,
      }),
    { wrapper, initialProps: { sessionId: "s1" } },
  );
}

function sendFrame(
  options: StreamOptions,
  id: string,
  type: string,
  entry: CommandInvocation,
) {
  act(() => {
    options.onFrame({
      id,
      event: type,
      data: JSON.stringify({ ...entry, type }),
    });
  });
}

afterEach(() => {
  cleanup();
  stream.mockClear();
});

it("merges paginated history, early completion, late receipts and replay by invocation", async () => {
  const template = {
    invocation_id: "template",
    name: "team/review",
    kind: "template",
    source: "workspace",
    session_id: "s1",
    created_at: running.created_at,
    turn_id: "turn",
    user_message_id: "message",
  };
  const get = vi.fn(async (_path, options) => ({
    data: options.params.query.cursor
      ? { items: [template], next_cursor: null }
      : { items: [running], next_cursor: "next" },
  }));
  const { result, rerender } = fixture(get);
  const options = stream.mock.calls[0][0];
  expect(options.url).toBe("http://localhost/v1/sessions/s1/events");
  expect(options.token).toBe("test");
  await waitFor(() => expect(result.current.invocations).toHaveLength(2));
  sendFrame(options, "3", "command.completed", done);
  act(() => result.current.accept(receipt));
  sendFrame(options, "3", "command.completed", {
    ...done,
    result: { code: "failed", detail: "Replay" },
  });
  sendFrame(options, "2", "command.invoked", running);
  await waitFor(() => expect(get).toHaveBeenCalledTimes(4));
  expect(result.current.invocations).toHaveLength(2);
  expect(result.current.invocations[0]).toMatchObject(done);

  get.mockResolvedValue({ data: { items: [], next_cursor: null } });
  rerender({ sessionId: "s2" });
  expect(options.signal.aborted).toBe(true);
  sendFrame(options, "4", "command.completed", done);
  expect(result.current.invocations).toEqual([]);
  expect(stream.mock.lastCall?.[0].url).toContain("/s2/events");
});

it.each([
  { returned: ["a", "a"], requested: [undefined, "a"] },
  { returned: ["a", "b", "a"], requested: [undefined, "a", "b"] },
])("stops command history pagination when cursors are $returned", async ({
  returned,
  requested,
}) => {
  const get = vi.fn(async (_path, _options) => ({
    data: { items: [], next_cursor: null as string | null },
  }));
  for (const next_cursor of returned) {
    get.mockResolvedValueOnce({ data: { items: [], next_cursor } });
  }
  const { result } = fixture(get);

  await waitFor(() => expect(result.current.historyError).toBe(true));
  expect(
    get.mock.calls.map(([, options]) => options.params.query.cursor),
  ).toEqual(requested);
});

it("preserves history and live updates after a cursor cycle and retries from the first page", async () => {
  const live = { ...done, invocation_id: "live", type: "command.completed" };
  const refreshed = { ...done, invocation_id: "refreshed" };
  const get = vi.fn(async (_path, _options) => ({
    data: { items: [refreshed], next_cursor: null as string | null },
  }));
  get.mockResolvedValueOnce({ data: { items: [done], next_cursor: null } });
  const { result } = fixture(get);
  const options = stream.mock.calls[0][0];
  await waitFor(() => expect(result.current.invocations).toEqual([done]));
  sendFrame(options, "1", live.type, live);

  get
    .mockResolvedValueOnce({ data: { items: [refreshed], next_cursor: "a" } })
    .mockResolvedValueOnce({ data: { items: [], next_cursor: "a" } });
  act(() => options.onOpen?.());

  await waitFor(() => expect(result.current.historyError).toBe(true));
  expect(result.current.invocations).toEqual([done, live]);

  get.mockResolvedValueOnce({ data: { items: [], next_cursor: "a" } });
  await act(async () => {
    await result.current.retry();
  });

  await waitFor(() => {
    expect(result.current.historyError).toBe(false);
    expect(result.current.invocations).toEqual([refreshed, live]);
  });
  expect(
    get.mock.calls.map(([, options]) => options.params.query.cursor),
  ).toEqual([undefined, undefined, "a", undefined, "a"]);
});

it("recovers a missed terminal event by polling while offline", async () => {
  let entry: CommandInvocation = running;
  const get = vi.fn(async () => ({
    data: { items: [entry], next_cursor: null },
  }));
  const { result } = fixture(get);
  const options = stream.mock.calls[0][0];
  await waitFor(() => expect(result.current.invocations[0]).toEqual(running));
  act(() => options.onDisconnect());
  entry = done;
  await waitFor(() => expect(result.current.invocations[0]).toEqual(done), {
    timeout: 3000,
  });
});

it("reopens an expired cursor and reads again after the new stream opens", async () => {
  let entry: CommandInvocation = running;
  const get = vi.fn(async () => ({
    data: { items: [entry], next_cursor: null },
  }));
  const { result } = fixture(get);
  const options = stream.mock.calls[0][0];
  await waitFor(() => expect(result.current.invocations[0]).toEqual(running));
  await act(async () => expect(await options.onExpired()).toBe("reconnect"));
  entry = done;
  act(() => options.onOpen?.());
  await waitFor(() => expect(result.current.invocations[0]).toEqual(done));
  expect(get.mock.calls.length).toBeGreaterThanOrEqual(3);
});
