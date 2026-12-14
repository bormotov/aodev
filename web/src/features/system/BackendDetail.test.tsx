// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ConnectionInfo } from "../connection/Connection";
import { BackendDetail } from "./BackendDetail";

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({ GET: mocks.get, POST: mocks.post }),
}));

const connection: ConnectionInfo = {
  baseUrl: "http://localhost/v1",
  token: "session-token",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["backends", "backend-model-catalog"],
};

function renderDetail() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <BackendDetail connection={connection} backendId="ollama" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("loads and refreshes a supported catalog while keeping readiness separate", async () => {
  let reads = 0;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({
        data: { capabilities: ["backend-model-catalog"] },
      });
    if (path === "/backends/{backend_id}/models") {
      reads += 1;
      return Promise.resolve({
        data: { models: [{ id: reads === 1 ? "model-a" : "model-b" }] },
      });
    }
    return Promise.resolve({
      data: {
        id: "ollama",
        kind: "ollama",
        model: "default",
        supports_model_catalog: true,
      },
    });
  });
  mocks.post.mockResolvedValue({ data: { ok: true, detail: "ready" } });
  renderDetail();
  expect(await screen.findByText("model-a")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(await screen.findByText("model-b")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Check" }));
  expect(await screen.findByText(/Ready: ready/)).toBeTruthy();
  expect(mocks.post).toHaveBeenCalledWith("/backends/{backend_id}/check", {
    params: { path: { backend_id: "ollama" } },
  });
});

it("lists saved agents selecting a backend, including agents on its default model", async () => {
  connection.capabilities = ["backends", "agents"];
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/agents"
          ? {
              items: [
                {
                  id: "a",
                  name: "Explicit model",
                  backend_id: "ollama",
                  model: "m1",
                },
                {
                  id: "b",
                  name: "Default model",
                  backend_id: "ollama",
                  model: null,
                },
              ],
              next_cursor: null,
            }
          : { id: "ollama", kind: "ollama", model: "default" },
    }),
  );
  renderDetail();
  expect(
    await screen.findByRole("heading", {
      name: "Agents selecting this backend (2)",
    }),
  ).toBeTruthy();
  expect(screen.getByText("Explicit model")).toBeTruthy();
  expect(screen.getByText("Default model")).toBeTruthy();
  connection.capabilities = ["backends", "backend-model-catalog"];
});

it("retains the last catalog after a failed refresh", async () => {
  let reads = 0;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({
        data: { capabilities: ["backend-model-catalog"] },
      });
    if (path === "/backends/{backend_id}/models") {
      reads += 1;
      return reads === 1
        ? Promise.resolve({ data: { models: [{ id: "last-good" }] } })
        : Promise.reject(new Error("offline"));
    }
    return Promise.resolve({
      data: { id: "ollama", kind: "ollama", supports_model_catalog: true },
    });
  });
  renderDetail();
  expect(await screen.findByText("last-good")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(await screen.findByText(/last loaded list/i)).toBeTruthy();
  expect(screen.getByText("last-good")).toBeTruthy();
});

it("issues no catalog request when the backend does not support it", async () => {
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({
        data: { capabilities: ["backend-model-catalog"] },
      });
    return Promise.resolve({
      data: {
        id: "ollama",
        kind: "ollama",
        supports_model_catalog: false,
      },
    });
  });
  renderDetail();
  expect(await screen.findByText("Kind: ollama")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Check" })).toBeTruthy();
  expect(
    mocks.get.mock.calls.filter(
      ([path]) => path === "/backends/{backend_id}/models",
    ),
  ).toHaveLength(0);
  expect(screen.queryByText("Available models")).toBeNull();
});

it("shows a muted note when a configured backend is not running yet", async () => {
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({ data: { capabilities: [] } });
    return Promise.resolve({
      data: undefined,
      error: {
        type: "about:blank",
        title: "Backend not found",
        status: 404,
        code: "backend_not_found",
      },
      response: new Response(null, { status: 404 }),
    });
  });
  renderDetail();
  const note = await screen.findByText(
    "This backend is not running. Enabled backends become available after a server restart.",
  );
  expect(note.classList.contains("muted")).toBe(true);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("button", { name: "Check" })).toBeNull();
});

it("keeps backend load failures as alerts", async () => {
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({ data: { capabilities: [] } });
    return Promise.resolve({
      data: undefined,
      response: new Response(null, { status: 500 }),
    });
  });
  renderDetail();
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe("Could not load backends.");
  expect(screen.queryByText(/not running/)).toBeNull();
});
