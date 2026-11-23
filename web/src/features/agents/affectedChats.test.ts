import { expect, it, vi } from "vitest";
import type { createApi } from "../../api/client";
import { fetchAffectedChats } from "./affectedChats";

const api = { GET: vi.fn() } as unknown as ReturnType<typeof createApi>;
const session = (
  id: string,
  updated_at: string,
  title: string,
  agent_id = "a",
) => ({ id, updated_at, title, agent_id }) as never;

it("scans every page with the same agent filter, deduplicates, and checks durable ownership", async () => {
  const get = vi.mocked(api.GET);
  get.mockReset();
  get
    .mockResolvedValueOnce({
      data: {
        items: [session("one", "2026-11-23T11:00:00Z", "One")],
        next_cursor: "page-2",
      },
      response: new Response(null, { status: 200 }),
    } as never)
    .mockResolvedValueOnce({
      data: {
        items: [
          session("one", "2026-11-23T11:00:00Z", "Duplicate"),
          session("other", "2026-11-23T11:00:00Z", "Other", "b"),
        ],
        next_cursor: null,
      },
      response: new Response(null, { status: 200 }),
    } as never);
  const result = await fetchAffectedChats(
    api,
    "a",
    new AbortController().signal,
    Date.parse("2026-11-23T12:00:00Z"),
  );
  expect(get).toHaveBeenNthCalledWith(1, "/sessions", {
    params: { query: { agent_id: "a", limit: 200 } },
    signal: expect.any(AbortSignal),
  });
  expect(get).toHaveBeenNthCalledWith(2, "/sessions", {
    params: { query: { agent_id: "a", limit: 200, cursor: "page-2" } },
    signal: expect.any(AbortSignal),
  });
  expect(result).toEqual({
    recentTitles: [{ id: "one", title: "One" }],
    recentCount: 1,
    earlierCount: 0,
  });
});

it("uses one inclusive cutoff and counts every page while retaining the first five titles", async () => {
  const get = vi.mocked(api.GET);
  get.mockReset();
  get
    .mockResolvedValueOnce({
      data: {
        items: Array.from({ length: 5 }, (_, index) =>
          session(`r${index}`, "2026-11-22T12:00:00Z", `Recent ${index}`),
        ),
        next_cursor: "page-2",
      },
      response: new Response(null, { status: 200 }),
    } as never)
    .mockResolvedValueOnce({
      data: {
        items: [
          session("r5", "2026-11-23T11:59:59Z", "Recent 5"),
          session("old", "2026-11-22T11:59:59Z", "Old"),
        ],
        next_cursor: null,
      },
      response: new Response(null, { status: 200 }),
    } as never);
  const result = await fetchAffectedChats(
    api,
    "a",
    new AbortController().signal,
    Date.parse("2026-11-23T12:00:00Z"),
  );
  expect(result).toEqual({
    recentTitles: [
      { id: "r0", title: "Recent 0" },
      { id: "r1", title: "Recent 1" },
      { id: "r2", title: "Recent 2" },
      { id: "r3", title: "Recent 3" },
      { id: "r4", title: "Recent 4" },
    ],
    recentCount: 6,
    earlierCount: 1,
  });
});
