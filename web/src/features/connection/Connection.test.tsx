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
import { Connection } from "./Connection";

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

it("stores a token for this session after a protected request succeeds", async () => {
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
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() => expect(onConnect).toHaveBeenCalledOnce());
  expect(window.sessionStorage.getItem("aodev.token")).toBe("secret");
  expect(window.localStorage.getItem("aodev.token")).toBeNull();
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

it("persists a token only when remember is checked", async () => {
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
  const connected = vi.fn();
  render(<Connection onConnect={connected} />);
  fireEvent.change(screen.getByLabelText("Token (optional)"), {
    target: { value: "secret" },
  });
  fireEvent.click(screen.getByLabelText("Remember on this device"));
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() => expect(connected).toHaveBeenCalledOnce());
  expect(window.localStorage.getItem("aodev.token")).toBe("secret");
  expect(window.sessionStorage.getItem("aodev.token")).toBeNull();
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
