import { afterEach, describe, expect, it, vi } from "vitest";
import { streamTurn } from "./stream";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
function response(text: string) {
  return new Response(text, {
    headers: { "content-type": "text/event-stream" },
  });
}

describe("stream recovery", () => {
  it("retries with last event id after a drop and stops at terminal", async () => {
    vi.useFakeTimers();
    vi.spyOn(Math, "random").mockReturnValue(0);
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(
        response('id: 1\nevent: model.delta\ndata: {"type":"model.delta"}\n\n'),
      )
      .mockResolvedValueOnce(
        response(
          'id: 2\nevent: turn.finished\ndata: {"type":"turn.finished"}\n\n',
        ),
      );
    vi.stubGlobal("fetch", fetcher);
    const frames: string[] = [];
    const run = streamTurn({
      url: "https://example.test/events",
      token: "secret",
      signal: new AbortController().signal,
      onFrame: (frame) => {
        frames.push(frame.id);
        return frame.id === "2";
      },
      onExpired: async () => undefined,
      onUnauthorized: () => {},
      onDisconnect: () => {},
    });
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledOnce());
    await vi.advanceTimersByTimeAsync(1000);
    await run;
    expect(fetcher.mock.calls[1][1].headers["Last-Event-ID"]).toBe("1");
    expect(fetcher.mock.calls[1][1].headers.Authorization).toBe(
      "Bearer secret",
    );
    expect(fetcher.mock.calls.map(([, request]) => request.cache)).toEqual([
      "no-store",
      "no-store",
    ]);
    expect(frames).toEqual(["1", "2"]);
    vi.restoreAllMocks();
  });
  it("does not reconnect after expiry", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("", { status: 410 })),
    );
    const expired = vi.fn();
    await streamTurn({
      url: "/events",
      token: "",
      signal: new AbortController().signal,
      onFrame: () => false,
      onExpired: expired,
      onUnauthorized: () => {},
      onDisconnect: () => {},
    });
    expect(expired).toHaveBeenCalledOnce();
    expect(fetch).toHaveBeenCalledOnce();
  });
  it("reopens without the expired cursor when a fresh stream is requested", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(new Response("", { status: 410 }))
      .mockResolvedValueOnce(
        response(
          'id: 1\nevent: turn.finished\ndata: {"type":"turn.finished"}\n\n',
        ),
      );
    vi.stubGlobal("fetch", fetcher);
    const expired = vi.fn().mockResolvedValue("reconnect");
    const frames: string[] = [];
    await streamTurn({
      url: "https://example.test/events",
      token: "secret",
      signal: new AbortController().signal,
      onFrame: (frame) => {
        frames.push(frame.id);
        return frame.id === "1";
      },
      onExpired: expired,
      onUnauthorized: () => {},
      onDisconnect: () => {},
    });
    expect(expired).toHaveBeenCalledOnce();
    expect(fetcher).toHaveBeenCalledTimes(2);
    // The fresh connection carries no Last-Event-ID cursor.
    expect(fetcher.mock.calls[1][1].headers["Last-Event-ID"]).toBeUndefined();
    expect(fetcher.mock.calls[1][1].cache).toBe("no-store");
    expect(frames).toEqual(["1"]);
  });
  it("stops retries when detached", async () => {
    vi.useFakeTimers();
    const fetcher = vi.fn().mockRejectedValue(new TypeError("offline"));
    vi.stubGlobal("fetch", fetcher);
    const controller = new AbortController();
    const run = streamTurn({
      url: "/events",
      token: "",
      signal: controller.signal,
      onFrame: () => false,
      onExpired: async () => undefined,
      onUnauthorized: () => {},
      onDisconnect: () => controller.abort(),
    });
    await run;
    await vi.advanceTimersByTimeAsync(60000);
    expect(fetcher).toHaveBeenCalledOnce();
  });
});
