// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import info from "../../../../api/examples/info.example.json";
import {
  Connection,
  clearConnection,
  consumeLoginFragment,
} from "./Connection";

beforeEach(() => {
  for (const key of ["localStorage", "sessionStorage"]) {
    const data = new Map<string, string>();
    Object.defineProperty(window, key, {
      configurable: true,
      value: {
        getItem: (name: string) => data.get(name) ?? null,
        setItem: (name: string, value: string) => data.set(name, value),
        removeItem: (name: string) => data.delete(name),
        clear: () => data.clear(),
      },
    });
  }
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("persists a token after a protected request succeeds", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify(info), {
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], next_cursor: null }), {
          headers: { "content-type": "application/json" },
        }),
      ),
  );
  const onConnect = vi.fn();
  render(<Connection onConnect={onConnect} />);
  fireEvent.change(screen.getByLabelText("Token (optional)"), {
    target: { value: "secret" },
  });
  const connect = screen.getByRole("button", { name: "Connect" });
  expect(connect.classList.contains("btn-primary")).toBe(true);
  expect(connect.closest(".final-actions")?.children).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() => expect(onConnect).toHaveBeenCalledOnce());
  expect(window.sessionStorage.getItem("aodev.token")).toBeNull();
  expect(window.localStorage.getItem("aodev.token")).toBe("secret");
});

it("reports unauthorized even if public info succeeds", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify(info), {
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response("{}", {
          status: 401,
          headers: { "content-type": "application/json" },
        }),
      ),
  );
  render(<Connection onConnect={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Unauthorized",
  );
});

it("reuses saved credentials on startup", async () => {
  window.localStorage.setItem("aodev.url", "http://localhost");
  window.localStorage.setItem("aodev.token", "persisted");
  const fetcher = vi.fn().mockImplementation(async (request: Request) => {
    expect(request.headers.get("Authorization")).toBe("Bearer persisted");
    return new Response(
      JSON.stringify(request.url.endsWith("/info") ? info : { items: [] }),
      { headers: { "content-type": "application/json" } },
    );
  });
  vi.stubGlobal("fetch", fetcher);
  const connected = vi.fn();
  render(<Connection onConnect={connected} autoConnect />);
  await waitFor(() => expect(connected).toHaveBeenCalledOnce());
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it("automatically connects to the same origin and retries after an outage", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockRejectedValueOnce(new TypeError("offline"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify(info), {
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], next_cursor: null }), {
          headers: { "content-type": "application/json" },
        }),
      ),
  );
  const connected = vi.fn();
  render(<Connection onConnect={connected} autoConnect />);
  expect((await screen.findByRole("alert")).textContent).toContain("just up");
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() => expect(connected).toHaveBeenCalledOnce());
});

it("replaces stale credentials from a fragment before routing and retains them on reload", () => {
  window.localStorage.setItem("aodev.url", "http://old.example");
  window.localStorage.setItem("aodev.token", "stale");
  window.sessionStorage.setItem("aodev.token", "older");
  window.history.replaceState(null, "", "/?x=1#token=new%2Btoken");
  consumeLoginFragment();
  expect(window.location.hash).toBe("");
  expect(window.location.search).toBe("?x=1");
  expect(window.localStorage.getItem("aodev.url")).toBe(window.location.origin);
  expect(window.localStorage.getItem("aodev.token")).toBe("new+token");
  expect(window.sessionStorage.getItem("aodev.token")).toBeNull();
  consumeLoginFragment();
  expect(window.localStorage.getItem("aodev.token")).toBe("new+token");
  clearConnection();
  expect(window.localStorage.getItem("aodev.token")).toBeNull();
  expect(window.localStorage.getItem("aodev.url")).toBeNull();
  window.history.replaceState(null, "", "/");
});

it("rejects a server without mandatory capabilities", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ...info, capabilities: [] }), {
        headers: { "content-type": "application/json" },
      }),
    ),
  );
  render(<Connection onConnect={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "missing required capabilities",
  );
});
