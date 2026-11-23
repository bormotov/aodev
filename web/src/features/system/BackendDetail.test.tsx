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
