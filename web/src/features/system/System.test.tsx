// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { System } from "./System";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    POST: mocks.post,
  }),
}));

const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
};

function renderSystem() {
  return render(<System connection={connection} />);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mocks.get.mockClear();
  mocks.post.mockClear();
});

it("shows a System snapshot, backends and connection information", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "0.1.0",
          capabilities: ["sessions", "backends"],
        },
      };
    }
    if (path === "/backends") {
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    }
    return { data: undefined };
  });
  renderSystem();
  await screen.findByText("aodev");
  await screen.findByText("0.1.0");
  await screen.findByText("sessions, backends");
  await screen.findByText("http://localhost/v1");
  await screen.findByText("no");
});

it("renders a backend card and links to its detail page", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "0.1.0",
          capabilities: ["sessions", "backends"],
        },
      };
    }
    if (path === "/backends") {
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    }
    return { data: undefined };
  });
  renderSystem();
  const link = await screen.findByText("stub");
  expect(link.closest("a")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Check" })).toBeTruthy();
});

it("shows an empty state when there are no backends", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { backends: [] },
  }));
  renderSystem();
  expect(await screen.findByText("No sessions yet.")).toBeTruthy();
});

it("displays an error message when the request fails", async () => {
  mocks.get.mockImplementationOnce(async () => {
    throw new Error("network down");
  });
  renderSystem();
  expect(await screen.findByRole("alert")).toBeTruthy();
});

it("records requests when the refresh button is pressed", async () => {
  const calls: string[] = [];
  mocks.get.mockImplementation(async (path: string) => {
    calls.push(path);
    return { data: undefined };
  });
  renderSystem();
  await screen.findByRole("button", { name: "Refresh" });
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() => expect(calls).toContain("/info"));
  expect(calls).toContain("/backends");
});

it("renders a seeded backend card", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { backends: [{ id: "stub", kind: "stub" }] },
  }));
  renderSystem();
  await screen.findByText("stub");
});

it("renders backends as list rows with a readiness check", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "1.0.0",
          capabilities: ["sessions", "backends"],
        },
      };
    }
    if (path === "/backends") {
      return {
        data: {
          backends: [
            { id: "stub", kind: "stub", model: "stub-1" },
            { id: "ollama", kind: "ollama" },
          ],
        },
      };
    }
    return { data: undefined };
  });
  mocks.post.mockResolvedValue({
    data: { ok: true, detail: "stub is ready" },
    response: { status: 200 },
  });
  renderSystem();

  const rows = await screen.findAllByRole("listitem");
  expect(rows).toHaveLength(2);
  expect(rows[0].className).toContain("backend-row");
  expect(rows[0].textContent).toContain("stub-1");

  // Run the readiness check from the row and show status plus detail.
  fireEvent.click(screen.getAllByRole("button", { name: "Check" })[0]);
  await screen.findByText("Ready");
  await screen.findByText("stub is ready");
  expect(mocks.post).toHaveBeenCalledWith(
    "/backends/{backend_id}/check",
    expect.anything(),
  );
});

const inventoryData = {
  storage: { type: "sqlite", path: "data/aodev.db", details: {} },
  memory: { implementation: "in-memory", details: {} },
  backends: [{ id: "stub", kind: "stub", model: null }],
  tools: [
    { name: "echo", availability: "available" },
    { name: "cd", availability: "unknown" },
  ],
  config: {
    source: "file",
    file: "aodev.toml",
    contents: '[[backends]]\nid = "stub"\n',
  },
};

function mockWithInventory() {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "1.0.0",
          capabilities: ["sessions", "system-inventory"],
        },
      };
    }
    if (path === "/backends") {
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    }
    if (path === "/inventory") {
      return { data: inventoryData };
    }
    return { data: undefined };
  });
}

it("displays inventory storage, memory, config and tools when supported", async () => {
  mockWithInventory();
  renderSystem();
  await screen.findByText("Inventory");
  await screen.findByText("sqlite");
  await screen.findByText("data/aodev.db");
  await screen.findByText("in-memory");
  await screen.findByText("aodev.toml");
  await screen.findByText("echo");
  await screen.findByText("available");
});

it("renders sanitized configuration contents as text", async () => {
  mockWithInventory();
  renderSystem();
  const pre = await screen.findByText(/\[\[backends\]\]/);
  expect(pre.tagName).toBe("PRE");
  expect(pre.textContent).toContain('id = "stub"');
});

it("shows an unsupported message for older servers without the capability", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "1.0.0",
          capabilities: ["sessions"],
        },
      };
    }
    if (path === "/backends") {
      return { data: { backends: [] } };
    }
    return { data: undefined };
  });
  renderSystem();
  expect(
    await screen.findByText(
      "System inventory is not available on this server.",
    ),
  ).toBeTruthy();
  expect(mocks.get).not.toHaveBeenCalledWith("/inventory");
});

it("reloads inventory when the refresh button is pressed", async () => {
  mockWithInventory();
  renderSystem();
  await screen.findByText("Inventory");
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(([p]) => p === "/inventory").length,
    ).toBeGreaterThanOrEqual(2),
  );
});
