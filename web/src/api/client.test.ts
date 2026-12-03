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
