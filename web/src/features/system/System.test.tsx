// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { System } from "./System";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    POST: mocks.post,
    PATCH: mocks.patch,
    DELETE: mocks.delete,
  }),
}));

const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
};

function renderSystem(
  section?: string,
  backendId?: string,
  integrationId?: string,
) {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <System
        connection={connection}
        section={section}
        backendId={backendId}
        integrationId={integrationId}
      />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  const data = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (name: string) => data.get(name) ?? null,
      setItem: (name: string, value: string) => data.set(name, value),
      removeItem: (name: string) => data.delete(name),
      clear: () => data.clear(),
    },
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/#/system");
  mocks.get.mockClear();
  mocks.post.mockClear();
  mocks.patch.mockClear();
  mocks.delete.mockClear();
});

it("shows a System snapshot, backends and connection information", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "0.1.0",
          server_version: "1.4.0",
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
  expect(screen.getByText("API version").nextElementSibling?.textContent).toBe(
    "0.1.0",
  );
  expect(
    screen.getByText("Server version").nextElementSibling?.textContent,
  ).toBe("1.4.0");
  expect(screen.getByText("UI version").nextElementSibling?.textContent).toBe(
    __UI_VERSION__,
  );
  expect(screen.getByText("Build time").nextElementSibling?.textContent).toBe(
    __BUILD_TIME__ ?? "not available",
  );
  expect(screen.getByText("Commit").nextElementSibling?.textContent).toBe(
    __COMMIT__ ?? "not available",
  );
  await screen.findByText("sessions, backends");
  await screen.findByText("http://localhost/v1");
  await screen.findByText("no");
});

it("does not substitute the API version when server version is absent", async () => {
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
    return { data: undefined };
  });
  renderSystem();
  await screen.findByText("1.0.0");
  expect(
    screen.getByText("Server version").nextElementSibling?.textContent,
  ).toBe("not available");
  expect(screen.getByText("API version").nextElementSibling?.textContent).toBe(
    "1.0.0",
  );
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
  expect(rows[0].textContent).toContain("ollama");
  expect(rows[1].textContent).toContain("stub-1");

  // Run the readiness check from the row and show status plus detail.
  fireEvent.click(within(rows[1]).getByRole("button", { name: "Check" }));
  const readiness = await screen.findByText("Ready");
  expect(
    readiness
      .closest(".backend-row-status")
      ?.firstElementChild?.classList.contains("status-dot"),
  ).toBe(true);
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

it("displays storage, memory and tools without the inventory configuration file", async () => {
  mockWithInventory();
  renderSystem();
  await screen.findByText("Inventory");
  await screen.findByText("sqlite");
  await screen.findByText("data/aodev.db");
  await screen.findByText("in-memory");
  await screen.findByText(/echo/);
  expect(screen.queryByText("aodev.toml")).toBeNull();
  expect(screen.queryByText("Configuration source")).toBeNull();
  expect(screen.queryByText(/\[\[backends\]\]/)).toBeNull();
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

const configData = {
  managed_path: "data/aodev.toml",
  options: [
    {
      key: ["server", "port"],
      value: 8000,
      source: "config:runtime.toml",
      pending_value: 8080,
    },
    {
      key: ["backends", "model"],
      backend_id: "local",
      value: "old",
      source: "config:team.toml",
      pending_value: "new",
    },
    {
      key: ["logging", "file"],
      value: "********",
      source: "managed",
      pending_value: "********",
    },
    {
      key: ["storage", "path"],
      value: "data.db",
      source: "managed",
      pending_value: null,
    },
    {
      key: ["disk_skills", "workspace_roots"],
      value: ["/workspace"],
      source: "managed",
    },
    { key: ["server", "host"], value: "127.0.0.1", source: "default" },
    { key: ["server", "exec_unknown"], value: "x", source: "default" },
    {
      key: ["server", "cors_origins"],
      value: ["https://example.test"],
      source: "default",
    },
    { key: ["server", "allowed_hosts"], value: [], source: "default" },
    { key: ["server", "web_dir"], value: null, source: "default" },
    { key: ["options"], backend_id: "ollama", value: {}, source: "default" },
    {
      key: ["api_key_env"],
      backend_id: "ollama",
      value: null,
      source: "default",
    },
    { key: ["workspace", "root"], value: null, source: "default" },
    { key: ["workspace", "exec_enabled"], value: false, source: "default" },
  ],
};

function mockConfigSystem(
  capabilities = [
    "sessions",
    "system-configuration",
    "system-configuration-write",
  ],
  configuration: components["schemas"]["SystemConfig"] = configData,
) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: { implementation: "aodev", version: "1.0", capabilities },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return {
        data: configuration,
        response: new Response(null, { headers: { ETag: '"rev-1"' } }),
      };
    return { data: undefined };
  });
}

it("loads effective configuration only when its capability is advertised", async () => {
  mockConfigSystem(["sessions"]);
  renderSystem();
  await screen.findByRole("heading", { name: "System" });
  await screen.findByText("1.0");
  expect(
    screen.queryByRole("region", { name: "Running configuration" }),
  ).toBeNull();
  expect(mocks.get).not.toHaveBeenCalledWith("/system/config");
  expect(mocks.get).not.toHaveBeenCalledWith("/system/config/sources");
});

it("shows Memory statistics, exact filtering, search and entry details", async () => {
  const entry = {
    id: "entry-1",
    text: "remember this result",
    scope: { kind: "project", binding_id: "p-1" },
    source: { agent_id: "a-1", session_id: "s-1" },
    metadata: { source: "test" },
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-02T00:00:00Z",
    deleted_at: null,
  };
  mocks.get.mockImplementation(
    async (
      path: string,
      _options?: {
        params?: {
          query?: Record<string, unknown>;
          path?: Record<string, string>;
        };
      },
    ) => {
      if (path === "/info")
        return {
          data: {
            implementation: "test",
            version: "1.0",
            capabilities: ["sessions", "memory", "memory-scope-filter"],
          },
        };
      if (path === "/backends") return { data: { backends: [] } };
      if (path === "/memory/stats")
        return {
          data: {
            total_entries: 1,
            deleted_entries: 0,
            by_scope: {
              system: 0,
              workspace: 0,
              project: 1,
              agent: 0,
              user: 0,
            },
            by_project: { "p-1": 1 },
            last_write_at: null,
            storage_location: "/tmp/memory.db",
            storage_size_bytes: 12,
          },
        };
      if (path === "/memory/entries/{entry_id}") return { data: entry };
      if (path === "/memory/search") return { data: { items: [entry] } };
      if (path === "/memory/entries")
        return { data: { items: [entry], cursor: null } };
      return { data: undefined };
    },
  );
  renderSystem("memory");
  await screen.findByText("/tmp/memory.db");
  expect(await screen.findByText("remember this result")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(([path]) => path === "/memory/stats"),
    ).toHaveLength(2),
  );
  fireEvent.change(screen.getByLabelText("Scope kind"), {
    target: { value: "project" },
  });
  fireEvent.change(screen.getByLabelText("Binding ID"), {
    target: { value: "p-1" },
  });
  fireEvent.change(screen.getByLabelText("Search memory"), {
    target: { value: "remember" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  await screen.findByText("remember this result");
  expect(mocks.get).toHaveBeenCalledWith(
    "/memory/search",
    expect.objectContaining({
      params: {
        query: expect.objectContaining({
          scope_kind: "project",
          scope_id: "p-1",
          mode: "all",
        }),
      },
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "remember this result" }));
  expect(await screen.findByText(/source agent:/i)).toBeTruthy();
  expect(
    screen
      .getByRole("region", { name: "Memory entry details" })
      .querySelectorAll("pre")[1].textContent,
  ).toContain('"source": "test"');
  const user = userEvent.setup();
  const trigger = screen.getByRole("button", { name: "Mark as deleted" });
  await user.click(trigger);
  let dialog = await screen.findByRole("dialog", {
    name: "Delete this memory entry?",
  });
  expect(within(dialog).getByText(/remember this result/)).toBeTruthy();
  expect(document.activeElement).toBe(
    within(dialog).getByRole("button", { name: "Cancel" }),
  );
  await user.keyboard("{Escape}");
  await waitFor(() => expect(document.activeElement).toBe(trigger));
  expect(mocks.delete).not.toHaveBeenCalled();

  let resolveDelete: (result: { response: { status: number } }) => void =
    () => {};
  mocks.delete.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        resolveDelete = resolve;
      }),
  );
  await user.click(trigger);
  dialog = await screen.findByRole("dialog", {
    name: "Delete this memory entry?",
  });
  const confirm = within(dialog).getByRole("button", {
    name: "Mark as deleted",
  }) as HTMLButtonElement;
  await user.click(confirm);
  expect(confirm.disabled).toBe(true);
  await user.keyboard("{Escape}");
  expect(screen.getByRole("dialog")).toBe(dialog);
  resolveDelete({ response: { status: 500 } });
  await within(dialog).findByText(
    "Could not delete this entry. It remains unchanged.",
  );

  mocks.delete.mockResolvedValue({ response: { status: 204 } });
  await user.click(confirm);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByRole("button", { name: "Mark as deleted" })).toBeNull();
  await waitFor(() =>
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Close" }),
    ),
  );
  expect(mocks.delete).toHaveBeenCalledTimes(2);
});

it("paginates memory entries and restarts at the first page after filters change", async () => {
  const calls: Array<{ path: string; options?: unknown }> = [];
  mocks.get.mockImplementation(async (path: string, options?: unknown) => {
    calls.push({ path, options });
    if (path === "/info")
      return {
        data: {
          implementation: "test",
          version: "1.0",
          capabilities: ["sessions", "memory", "memory-scope-filter"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/memory/stats")
      return {
        data: {
          total_entries: 0,
          deleted_entries: 0,
          by_scope: { system: 0, workspace: 0, project: 0, agent: 0, user: 0 },
          by_project: {},
          last_write_at: null,
          storage_location: null,
          storage_size_bytes: null,
        },
      };
    if (path === "/memory/entries") {
      const query = (options as { params: { query: { cursor?: string } } })
        .params.query;
      const item = {
        id: query.cursor ? "entry-2" : "entry-1",
        text: query.cursor ? "second page" : "first page",
        scope: { kind: "system" },
        source: { agent_id: null, session_id: null },
        metadata: {},
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
        deleted_at: null,
      };
      return {
        data: { items: [item], cursor: query.cursor ? null : "page-2" },
      };
    }
    return { data: undefined };
  });
  renderSystem("memory");
  await screen.findByText("first page");
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("second page")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Scope kind"), {
    target: { value: "project" },
  });
  fireEvent.change(screen.getByLabelText("Binding ID"), {
    target: { value: "p-1" },
  });
  await vi.waitFor(() => {
    const filteredCalls = calls.filter(
      (call) =>
        call.path === "/memory/entries" &&
        JSON.stringify(call.options).includes('"scope_id":"p-1"'),
    );
    expect(filteredCalls.length).toBeGreaterThan(0);
  });
  const listCalls = calls.filter((call) => call.path === "/memory/entries");
  expect(listCalls.at(-1)?.options).toEqual(
    expect.objectContaining({
      params: {
        query: expect.objectContaining({
          cursor: undefined,
          scope_kind: "project",
        }),
      },
    }),
  );
});

it("does not show the Memory tab when the capability is absent", async () => {
  mockConfigSystem(["sessions"]);
  renderSystem();
  await screen.findByRole("heading", { name: "System" });
  expect(screen.queryByRole("tab", { name: "Memory" })).toBeNull();
  expect(mocks.get).not.toHaveBeenCalledWith("/memory/stats");
});

it("orders Backends, Integrations, and Memory tabs when both capabilities are advertised", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "test",
          version: "1.0",
          capabilities: [
            "sessions",
            "system-configuration",
            "system-configuration-write",
            "integrations",
            "memory",
          ],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/integrations") return { data: [] };
    return { data: undefined };
  });
  renderSystem();
  await screen.findByRole("tab", { name: /Backends/ });
  await screen.findByRole("tab", { name: /Integrations/ });
  await screen.findByRole("tab", { name: /Memory/ });
  const tabs = screen.getAllByRole("tab");
  expect(tabs.map((tab) => tab.textContent)).toEqual([
    "System",
    "Server",
    "Workspace",
    "Backends",
    "Integrations",
    "Memory",
  ]);
});

it("shows Integrations without system configuration support", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "test",
          version: "1.0",
          capabilities: ["sessions", "integrations"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/integrations") return { data: [] };
    return { data: undefined };
  });
  renderSystem();
  await screen.findByRole("tab", { name: /Integrations/ });
  fireEvent.click(screen.getByRole("tab", { name: /Integrations/ }));
  expect(
    screen
      .getByRole("tab", { name: /Integrations/ })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(mocks.get).not.toHaveBeenCalledWith("/system/config");
});

const integrationCatalog = [
  {
    id: "exa",
    name: "Exa",
    endpoint: "https://api.exa.ai",
    skill_id: null,
    skill_body: null,
    has_api_key: true,
    status: "ready" as const,
  },
  {
    id: "tavily",
    name: "Tavily",
    endpoint: "https://api.tavily.com",
    skill_id: null,
    skill_body: null,
    has_api_key: false,
    status: "needs_api_key" as const,
  },
];

function mockIntegrationSystem(capabilities: string[]) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: { implementation: "test", version: "1.0", capabilities },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/integrations") return { data: integrationCatalog };
    if (path === "/system/config")
      return configResponse({ managed_path: null, options: [] });
    return { data: undefined };
  });
}

it.each([
  ["with", ["sessions", "system-configuration", "integrations"]],
  ["without", ["sessions", "integrations"]],
])("opens an addressed integration detail %s system configuration support", async (_label, capabilities) => {
  mockIntegrationSystem(capabilities);
  renderSystem("integrations", undefined, "exa");
  expect(await screen.findByRole("heading", { name: "Exa" })).toBeTruthy();
  expect(
    screen
      .getByRole("tab", { name: /Integrations/ })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(
    screen.getByRole("link", { name: /Exa/ }).getAttribute("aria-current"),
  ).toBe("true");
  expect(
    screen.getByRole("link", { name: /Tavily/ }).getAttribute("aria-current"),
  ).toBeNull();
  expect(mocks.get).toHaveBeenCalledWith("/integrations");
});

it("explains an unknown integration id and keeps the catalog usable", async () => {
  mockIntegrationSystem(["sessions", "integrations"]);
  renderSystem("integrations", undefined, "ghost");
  expect(
    await screen.findByRole("heading", { name: "Integration not found" }),
  ).toBeTruthy();
  expect(screen.getByText(/not in the catalog/)).toBeTruthy();
  expect(
    screen
      .getByRole("tab", { name: /Integrations/ })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(screen.getByRole("link", { name: /Exa/ })).toBeTruthy();

  fireEvent.click(screen.getByRole("link", { name: /Exa/ }));
  expect(window.location.hash).toBe("#/system/integrations/exa");
  expect(await screen.findByRole("heading", { name: "Exa" })).toBeTruthy();
});

it("resizes the integration list with a preference separate from backends", async () => {
  window.localStorage.removeItem("aodev.backendListWidth");
  window.localStorage.removeItem("aodev.integrationListWidth");
  mockIntegrationSystem(["sessions", "integrations"]);
  renderSystem("integrations");
  const resizer = await screen.findByRole("separator", {
    name: "Resize integration list",
  });
  fireEvent.keyDown(resizer, { key: "ArrowRight" });
  expect(window.localStorage.getItem("aodev.integrationListWidth")).toBe("120");
  expect(window.localStorage.getItem("aodev.backendListWidth")).toBeNull();
});

it("shows Memory settings without Memory API requests when only configured", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "test",
          version: "1.0",
          capabilities: [
            "sessions",
            "system-configuration",
            "system-configuration-write",
          ],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return {
        data: {
          ...configData,
          options: [
            ...configData.options,
            {
              key: ["memory", "path"],
              value: "/tmp/memory.db",
              source: "default",
            },
          ],
        },
        response: new Response(null, { headers: { ETag: '"rev-1"' } }),
      };
    return { data: undefined };
  });
  renderSystem();
  await screen.findByRole("tab", { name: /Memory/ });
  fireEvent.click(screen.getByRole("tab", { name: /Memory/ }));
  await screen.findByText("/tmp/memory.db");
  expect(screen.getByRole("button", { name: "Edit memory.path" })).toBeTruthy();
  expect(mocks.get).not.toHaveBeenCalledWith("/memory/stats");
});

it("offers the shared memory path editor when configuration is supported", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "test",
          version: "1.0",
          capabilities: [
            "sessions",
            "memory",
            "system-configuration",
            "system-configuration-write",
          ],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return {
        data: {
          ...configData,
          options: [
            ...configData.options,
            {
              key: ["memory", "path"],
              value: "/tmp/memory.db",
              source: "default",
            },
          ],
        },
        response: new Response(null, { headers: { ETag: '"memory-rev"' } }),
      };
    if (path === "/memory/stats")
      return {
        data: {
          total_entries: 0,
          deleted_entries: 0,
          by_scope: { system: 0, workspace: 0, project: 0, agent: 0, user: 0 },
          by_project: {},
          last_write_at: null,
          storage_location: "/tmp/memory.db",
          storage_size_bytes: 0,
        },
      };
    if (path === "/memory/entries") return { data: { items: [] } };
    return { data: undefined };
  });
  renderSystem("memory");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit memory.path" }),
  );
  expect(await screen.findByRole("dialog", { name: "Edit path" })).toBeTruthy();
  expect(screen.getByLabelText("path")).toBeTruthy();
});

it("shows running settings by section with their API masking and backend identity", async () => {
  mockConfigSystem();
  renderSystem();
  const overview = within(
    await screen.findByRole("region", { name: "Running configuration" }),
  );
  await overview.findByText("8000");
  expect(overview.getByRole("heading", { name: "server" })).toBeTruthy();
  expect(overview.getByText("Backend: local · backends.model")).toBeTruthy();
  expect(overview.getByText("old")).toBeTruthy();
  expect(overview.getByText("********")).toBeTruthy();
  expect(overview.queryByText("8080")).toBeNull();
  expect(overview.queryByText("new")).toBeNull();
  expect(overview.queryByRole("button")).toBeNull();
});

it("renders source details, backend identity and the pending restart count", async () => {
  mockConfigSystem();
  renderSystem("server");
  await screen.findByText("Effective configuration");
  expect((await screen.findAllByText("File")).length).toBeGreaterThan(0);
  expect(
    await screen.findByText("4 configuration options are staged for restart."),
  ).toBeTruthy();
  expect(screen.getByText("runtime.toml")).toBeTruthy();
  expect(
    screen.getAllByText("Overridden by File (runtime.toml).").length,
  ).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("tab", { name: /Backends/ }));
  fireEvent.click(await screen.findByRole("link", { name: /local/ }));
  expect(screen.getByText("team.toml")).toBeTruthy();
  expect(screen.getAllByText("Backend: local").length).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("tab", { name: /Logging/ }));
  expect(screen.getByText("Masked value changed")).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Edit logging.file" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: /Storage/ }));
  expect(screen.getByText("Removal staged")).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Edit storage.path" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: "Disk_skills" }));
  expect(screen.getByText("disk_skills › workspace_roots")).toBeTruthy();
  expect(screen.getByText('["/workspace"]')).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: /Server/ }));
  expect(screen.getByRole("button", { name: "Edit server.host" })).toBeTruthy();
  expect(
    screen.queryByRole("button", { name: "Edit server.exec_unknown" }),
  ).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Edit server.cors_origins" }),
  ).toBeNull();
});

it("displays unset and structured options in their tabs", async () => {
  mockConfigSystem();
  renderSystem("server");
  expect(await screen.findByText("server › web_dir")).toBeTruthy();
  expect(screen.getByText("server › allowed_hosts")).toBeTruthy();
  expect(screen.getByText("[]")).toBeTruthy();
  fireEvent.click(await screen.findByRole("tab", { name: /Backends/ }));
  fireEvent.click(await screen.findByRole("link", { name: /ollama/ }));
  expect(screen.getByText("api_key_env")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Advanced" }));
  expect(screen.getByText("options")).toBeTruthy();
  expect(screen.getByText("{}")).toBeTruthy();
});

it("shows ordered startup source locations and statuses on System", async () => {
  mockConfigSystem();
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return configResponse({ managed_path: "/data/aodev.toml", options: [] });
    if (path === "/system/config/sources")
      return {
        data: {
          sources: [
            { kind: "defaults", used: true },
            { kind: "managed", location: "/data/aodev.toml", used: false },
            { kind: "config", location: "/etc/runtime.toml", used: true },
            { kind: "config", location: "/etc/team.toml", used: true },
            { kind: "env", used: true },
          ],
        },
      };
    return { data: undefined };
  });
  renderSystem();
  await screen.findByText("/etc/runtime.toml");
  expect(screen.getByText("/etc/team.toml")).toBeTruthy();
  expect(screen.getAllByText("/data/aodev.toml").length).toBeGreaterThan(0);
  const lines =
    screen.getByRole("heading", { name: "Startup sources" }).parentElement
      ?.textContent ?? "";
  expect(lines.indexOf("Built-in defaults")).toBeLessThan(
    lines.indexOf("Managed"),
  );
  expect(lines.indexOf("Managed")).toBeLessThan(
    lines.indexOf("/etc/runtime.toml"),
  );
  expect(lines.indexOf("/etc/runtime.toml")).toBeLessThan(
    lines.indexOf("/etc/team.toml"),
  );
  expect(lines.indexOf("/etc/team.toml")).toBeLessThan(
    lines.indexOf("Environment"),
  );
  expect(screen.getByText(/Not read/)).toBeTruthy();
});

it("uses a route selected section and falls back for an unavailable section", async () => {
  mockConfigSystem();
  renderSystem("storage");
  expect(
    (await screen.findByRole("tab", { name: /Storage/ })).getAttribute(
      "aria-selected",
    ),
  ).toBe("true");
  cleanup();
  mockConfigSystem();
  renderSystem("missing-section");
  expect(
    (await screen.findByRole("tab", { name: "System" })).getAttribute(
      "aria-selected",
    ),
  ).toBe("true");
});

it("groups equal backend option names by ID and shows startup disablement reasons", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return configResponse({
        managed_path: null,
        options: [
          {
            key: ["backends", "model"],
            backend_id: "alpha",
            value: "a",
            source: "default",
          },
          {
            key: ["backends", "model"],
            backend_id: "beta",
            value: "b",
            source: "default",
          },
        ],
        components: [
          {
            backend_id: "alpha",
            state: "disabled",
            reason: "Missing prerequisite.",
          },
        ],
      });
    return { data: undefined };
  });
  renderSystem("backends");
  expect(await screen.findByRole("link", { name: /alpha/ })).toBeTruthy();
  expect(screen.getByRole("link", { name: /beta/ })).toBeTruthy();
  // No selection yet: neither backend's settings or reasons are shown.
  expect(screen.queryByText("Missing prerequisite.")).toBeNull();
  fireEvent.click(screen.getByRole("link", { name: /alpha/ }));
  expect(await screen.findByText("Missing prerequisite.")).toBeTruthy();
  expect(screen.getAllByText("Backend: alpha").length).toBeGreaterThan(0);
  expect(screen.getByText("a")).toBeTruthy();
  expect(screen.queryByText("b")).toBeNull();
  fireEvent.click(screen.getByRole("link", { name: /beta/ }));
  expect(await screen.findByText("b")).toBeTruthy();
  expect(screen.getAllByText("Backend: beta").length).toBeGreaterThan(0);
  expect(screen.queryByText("Missing prerequisite.")).toBeNull();
});

it.each([
  "default",
  "managed",
  "config:runtime.toml",
] as const)("offers the backend enabled editor for a %s source", async (source) => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return configResponse({
        managed_path: "aodev.toml",
        options: [
          { key: ["enabled"], backend_id: "local", value: true, source },
        ],
      });
    return { data: undefined };
  });
  renderSystem("backends", "local");
  expect(await screen.findByText("enabled")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Edit enabled" }));
  expect(await screen.findByRole("switch", { name: "enabled" })).toBeTruthy();
});

it("stages backend enablement by ID with the current revision and keeps runtime diagnostics", async () => {
  let revision = 1;
  let pending: boolean | null | undefined;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return configResponse(
        {
          managed_path: "aodev.toml",
          options: [
            {
              key: ["enabled"],
              backend_id: "local",
              value: true,
              source: "default",
              ...(pending === undefined ? {} : { pending_value: pending }),
            },
          ],
          components: [
            {
              backend_id: "local",
              state: "disabled",
              reason: "backend disabled by configuration",
            },
          ],
        },
        `"rev-${revision}"`,
      );
    return { data: undefined };
  });
  mocks.patch.mockImplementation(
    async (
      _path: string,
      request: { body: { backends: [{ enabled: boolean | null }] } },
    ) => {
      pending = request.body.backends[0].enabled ?? undefined;
      revision += 1;
      return {
        data: { changes: [] },
        response: new Response(null, {
          headers: { ETag: `"rev-${revision}"` },
        }),
      };
    },
  );

  renderSystem("backends", "local");
  expect(
    await screen.findByText("backend disabled by configuration"),
  ).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Edit enabled" }));
  const toggle = await screen.findByRole("switch", { name: "enabled" });
  expect((toggle as HTMLInputElement).checked).toBe(true);
  fireEvent.click(toggle);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: { backends: [{ id: "local", enabled: false }] },
  });
  expect(await screen.findByText("false")).toBeTruthy();
  expect(screen.getByText("backend disabled by configuration")).toBeTruthy();

  fireEvent.click(await screen.findByRole("button", { name: "Edit enabled" }));
  fireEvent.click(await screen.findByRole("switch", { name: "enabled" }));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(2));
  expect(mocks.patch.mock.calls[1][1]).toEqual({
    params: { header: { "If-Match": '"rev-2"' } },
    body: { backends: [{ id: "local", enabled: true }] },
  });

  fireEvent.click(await screen.findByRole("button", { name: "Edit enabled" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Reset to default" }),
  );
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(3));
  expect(mocks.patch.mock.calls[2][1]).toEqual({
    params: { header: { "If-Match": '"rev-3"' } },
    body: { backends: [{ id: "local", enabled: null }] },
  });
  expect(screen.getByText("backend disabled by configuration")).toBeTruthy();
});

it("shows backend enablement without an editor when managed writes are unavailable", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return configResponse({
        managed_path: null,
        options: [
          {
            key: ["enabled"],
            backend_id: "local",
            value: false,
            source: "managed",
          },
        ],
        components: [
          {
            backend_id: "local",
            state: "disabled",
            reason: "backend disabled by configuration",
          },
        ],
      });
    return { data: undefined };
  });
  renderSystem("backends", "local");
  expect(await screen.findByText("false")).toBeTruthy();
  expect(
    await screen.findByText("backend disabled by configuration"),
  ).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Edit enabled" })).toBeNull();
});

it("keeps runtime details visible when startup source history fails", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config/sources") throw new Error("offline");
    return { data: undefined };
  });
  renderSystem();
  expect(await screen.findByText("aodev")).toBeTruthy();
  expect(
    await screen.findByText("Startup source history is unavailable."),
  ).toBeTruthy();
});

it("infers a scalar editor from a default and opens a labelled accessible dialog", async () => {
  mockConfigSystem();
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.host" }),
  );
  const input = await screen.findByLabelText("host");
  expect(document.activeElement).toBe(input);
  expect((input as HTMLInputElement).value).toBe("127.0.0.1");
  expect(screen.getByText("The address the server binds to.")).toBeTruthy();
  fireEvent.keyDown(input, { key: "Escape" });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await vi.waitFor(() =>
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Edit server.host" }),
    ),
  );
});

it("can set the workspace root from an unset running value", async () => {
  mockConfigSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-1"' } }),
  });
  renderSystem("workspace");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit workspace.root" }),
  );
  const input = await screen.findByLabelText("root");
  expect((input as HTMLInputElement).value).toBe("");
  fireEvent.change(input, { target: { value: "/work/project" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(mocks.patch).toHaveBeenCalledWith("/system/config", {
    params: { header: { "If-Match": '"rev-1"' } },
    body: { workspace: { root: "/work/project" } },
  });
});

it("uses a switch for boolean options and leaves blank masked values unchanged", async () => {
  mockConfigSystem();
  renderSystem("server");
  fireEvent.click(await screen.findByRole("tab", { name: "Workspace" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit workspace.exec_enabled" }),
  );
  expect(
    await screen.findByRole("switch", { name: "exec_enabled" }),
  ).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("switch"), { key: "Escape" });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  fireEvent.click(screen.getByRole("tab", { name: /Logging/ }));
  fireEvent.click(screen.getByRole("button", { name: "Edit logging.file" }));
  const secret = await screen.findByLabelText("file");
  expect((secret as HTMLInputElement).type).toBe("password");
  expect((secret as HTMLInputElement).value).toBe("");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(mocks.patch).not.toHaveBeenCalled();
});

it("edits the server MCP enablement switch from the server section", async () => {
  mockConfigSystem(undefined, {
    ...configData,
    options: [
      { key: ["server", "mcp_enabled"], value: true, source: "default" },
    ],
  });
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.mcp_enabled" }),
  );
  expect(
    await screen.findByText(
      "Enable operator-managed MCP connections; changes apply after restart.",
    ),
  ).toBeTruthy();
  const toggle = await screen.findByRole("switch", { name: "mcp_enabled" });
  fireEvent.click(toggle);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0]).toEqual([
    "/system/config",
    expect.objectContaining({
      params: { header: { "If-Match": '"rev-1"' } },
      body: { server: { mcp_enabled: false } },
    }),
  ]);
});

it("edits the Reflection API key as write-only and clears it only on reset", async () => {
  mockConfigSystem(undefined, {
    ...configData,
    options: [
      ...configData.options,
      {
        key: ["api_key"],
        backend_id: "reflection",
        value: "[redacted]",
        source: "managed",
        pending_value: "[redacted]",
      },
    ],
  });
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("backends", "reflection");

  fireEvent.click(await screen.findByRole("button", { name: "Edit api_key" }));
  const input = await screen.findByLabelText("api_key");
  expect((input as HTMLInputElement).type).toBe("password");
  expect((input as HTMLInputElement).value).toBe("");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(mocks.patch).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Edit api_key" }));
  fireEvent.change(await screen.findByLabelText("api_key"), {
    target: { value: "new-reflection-secret" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual(
    expect.objectContaining({
      body: {
        backends: [{ id: "reflection", api_key: "new-reflection-secret" }],
      },
    }),
  );

  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "Edit api_key" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Reset to default" }),
  );
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(2));
  expect(mocks.patch.mock.calls[1][1]).toEqual(
    expect.objectContaining({
      body: { backends: [{ id: "reflection", api_key: null }] },
    }),
  );
});

it("submits one typed option with the exact revision and reset as null", async () => {
  mockConfigSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.port" }),
  );
  const input = await screen.findByLabelText("port");
  fireEvent.change(input, { target: { value: "8123" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0]).toEqual([
    "/system/config",
    expect.objectContaining({
      params: { header: { "If-Match": '"rev-1"' } },
      body: { server: { port: 8123 } },
    }),
  ]);
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  fireEvent.click(screen.getByRole("button", { name: "Edit server.port" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Reset to default" }),
  );
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(2));
  expect(mocks.patch.mock.calls[1][1]).toEqual(
    expect.objectContaining({ body: { server: { port: null } } }),
  );
});

it("validates integer fields and sends backend edits with their ID", async () => {
  mockConfigSystem();
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.port" }),
  );
  fireEvent.input(await screen.findByLabelText("port"), {
    target: { value: "2.5" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Enter a whole number.")).toBeTruthy();
  expect(mocks.patch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

  mocks.patch.mockImplementation(async () => {
    await new Promise((resolve) => setTimeout(resolve, 25));
    return { data: { changes: [] }, response: new Response(null) };
  });
  fireEvent.click(await screen.findByRole("tab", { name: /Backends/ }));
  fireEvent.click(await screen.findByRole("link", { name: /local/ }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit backends.model" }),
  );
  fireEvent.change(await screen.findByLabelText("model"), {
    target: { value: "new-model" },
  });
  const save = screen.getByRole("button", { name: "Save" });
  fireEvent.click(save);
  fireEvent.click(save);
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual(
    expect.objectContaining({
      body: { backends: [{ id: "local", model: "new-model" }] },
    }),
  );
});

function configResponse(
  data: components["schemas"]["SystemConfig"],
  etag = '"rev-1"',
) {
  return { data, response: new Response(null, { headers: { ETag: etag } }) };
}

it("reconciles a successful save with the latest running and pending values", async () => {
  const initial = {
    managed_path: "aodev.toml",
    options: [{ key: ["server", "port"], value: 8000, source: "managed" }],
  };
  const updated = {
    managed_path: "aodev.toml",
    options: [
      {
        key: ["server", "port"],
        value: 8000,
        source: "env",
        pending_value: 8001,
      },
    ],
  };
  let reads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return ++reads === 1
        ? configResponse(initial)
        : configResponse(updated, '"rev-2"');
    return { data: undefined };
  });
  mocks.patch.mockResolvedValue({
    data: {
      changes: [
        {
          key: ["server", "port"],
          stored_value: 8001,
          effective_value: 8000,
          overridden_by: "env",
          restart_required: true,
        },
      ],
    },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.port" }),
  );
  fireEvent.change(await screen.findByLabelText("port"), {
    target: { value: "8001" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    await screen.findByText("1 configuration option is staged for restart."),
  ).toBeTruthy();
  const serverTab = screen.getByRole("tab", { name: /Server/ });
  expect(
    serverTab.firstElementChild?.classList.contains("system-tab-indicator"),
  ).toBe(true);
  expect(serverTab.textContent).toContain(
    "Has pending or overridden configuration changes.",
  );
  const unmarkedSystemTab = screen.getByRole("tab", { name: "System" });
  expect(unmarkedSystemTab.querySelector(".system-tab-indicator")).toBeNull();
  expect(screen.getByText("Overridden by Environment.")).toBeTruthy();
  expect(screen.getByText("8001")).toBeTruthy();
  expect(screen.queryByRole("dialog")).toBeNull();

  const readsBeforeRefresh = reads;
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() => expect(reads).toBeGreaterThan(readsBeforeRefresh));
  expect(
    screen.getByRole("tab", { selected: true, name: /Server/ }),
  ).toBeTruthy();
  expect(screen.getByText("8001")).toBeTruthy();

  fireEvent.click(screen.getByRole("tab", { name: "System" }));
  const overview = within(
    screen.getByRole("region", { name: "Running configuration" }),
  );
  expect(overview.getByText("8000")).toBeTruthy();
  expect(overview.queryByText("8001")).toBeNull();
});

it("does not show a restart notice after a no-op save", async () => {
  const snapshot = {
    managed_path: "aodev.toml",
    options: [
      { key: ["server", "host"], value: "localhost", source: "default" },
    ],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config") return configResponse(snapshot);
    return { data: undefined };
  });
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-1"' } }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.host" }),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByText(/staged for restart/)).toBeNull();
});

it("reports a saved write when its refresh fails without repeating the PATCH", async () => {
  let reads = 0;
  const initial = {
    managed_path: "aodev.toml",
    options: [
      { key: ["server", "host"], value: "localhost", source: "default" },
    ],
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return ++reads === 1
        ? configResponse(initial)
        : { error: { title: "Unavailable" } };
    return { data: undefined };
  });
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.host" }),
  );
  fireEvent.change(await screen.findByLabelText("host"), {
    target: { value: "0.0.0.0" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    await screen.findByText(
      /was saved, but the latest values could not be reloaded/,
    ),
  ).toBeTruthy();
  expect(mocks.patch).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("button", { name: "Edit server.host" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
});

it("shows validation beside the field and clears it when the draft changes", async () => {
  mockConfigSystem();
  mocks.patch.mockResolvedValue({
    error: { title: "Invalid", detail: "Port must be in range." },
    response: new Response(null, { status: 400 }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.port" }),
  );
  const input = await screen.findByLabelText("port");
  fireEvent.change(input, { target: { value: "99999" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Port must be in range.")).toBeTruthy();
  fireEvent.change(input, { target: { value: "8081" } });
  expect(screen.queryByText("Port must be in range.")).toBeNull();
});

it("reloads a conflicted revision and requires an explicit resubmission", async () => {
  const initial = {
    managed_path: "aodev.toml",
    options: [{ key: ["server", "port"], value: 8000, source: "managed" }],
  };
  const latest = {
    managed_path: "aodev.toml",
    options: [
      {
        key: ["server", "port"],
        value: 9000,
        source: "managed",
        pending_value: 9001,
      },
    ],
  };
  let reads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return ++reads === 1
        ? configResponse(initial)
        : configResponse(latest, '"rev-2"');
    return { data: undefined };
  });
  mocks.patch.mockResolvedValueOnce({
    error: { title: "Conflict" },
    response: new Response(null, { status: 412 }),
  });
  mocks.patch.mockResolvedValueOnce({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-3"' } }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.port" }),
  );
  const input = await screen.findByLabelText("port");
  fireEvent.change(input, { target: { value: "8123" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    await screen.findByText(/Configuration changed elsewhere/),
  ).toBeTruthy();
  expect((input as HTMLInputElement).value).toBe("8123");
  expect(await screen.findByText(/Latest running value: 9000/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(2));
  expect(mocks.patch.mock.calls[1][1]).toEqual(
    expect.objectContaining({
      params: { header: { "If-Match": '"rev-2"' } },
      body: { server: { port: 8123 } },
    }),
  );
});

it("clears a secret draft when a revision conflict reloads the row", async () => {
  const secretConfig = {
    managed_path: "aodev.toml",
    options: [
      {
        key: ["backends", "base_url"],
        backend_id: "local",
        value: "https://user:*****@host",
        source: "managed",
      },
    ],
  };
  let reads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return ++reads === 1
        ? configResponse(secretConfig)
        : configResponse(secretConfig, '"rev-2"');
    return { data: undefined };
  });
  mocks.patch.mockResolvedValue({
    error: { title: "Conflict" },
    response: new Response(null, { status: 412 }),
  });
  renderSystem("server");
  fireEvent.click(await screen.findByRole("tab", { name: /Backends/ }));
  fireEvent.click(await screen.findByRole("link", { name: /local/ }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit backends.base_url" }),
  );
  const input = await screen.findByLabelText("base_url");
  fireEvent.change(input, { target: { value: "new-secret" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByText(/Configuration changed elsewhere/);
  expect((input as HTMLInputElement).value).toBe("");
});

it("disables conflicted saves when the reload fails", async () => {
  let reads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return ++reads === 1
        ? configResponse({
            managed_path: null,
            options: [
              { key: ["server", "port"], value: 8000, source: "managed" },
            ],
          })
        : { error: { title: "Offline" } };
    return { data: undefined };
  });
  mocks.patch.mockResolvedValue({
    error: { title: "Conflict" },
    response: new Response(null, { status: 412 }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.port" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    await screen.findByText(
      "The configuration changed, but the latest values could not be loaded. Refresh before trying again.",
    ),
  ).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Save" }).hasAttribute("disabled"),
  ).toBe(true);
});

it("keeps configuration visible but removes edit actions after read-only rejection", async () => {
  mockConfigSystem();
  mocks.patch.mockResolvedValue({
    error: { title: "Read only", detail: "Managed writes are disabled." },
    response: new Response(null, { status: 403 }),
  });
  renderSystem("server");
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit server.host" }),
  );
  fireEvent.change(await screen.findByLabelText("host"), {
    target: { value: "0.0.0.0" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    (
      await screen.findAllByText(
        "Managed configuration is read-only for this server run.",
      )
    ).length,
  ).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "Edit server.host" })).toBeNull();
  expect(screen.getByText("127.0.0.1")).toBeTruthy();
});

it("withholds edit controls when the configuration has no strong revision", async () => {
  mockConfigSystem();
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return {
        data: configData,
        response: new Response(null, { headers: { ETag: 'W/"weak"' } }),
      };
    return { data: undefined };
  });
  renderSystem("server");
  expect(await screen.findByText("Effective configuration")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Edit server.port" })).toBeNull();
  expect(screen.getByText(/no usable managed revision/)).toBeTruthy();
});

it("keeps inventory visible when configuration loading fails", async () => {
  mockWithInventory();
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-inventory", "system-configuration"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/inventory") return { data: inventoryData };
    if (path === "/system/config") return { error: { title: "unavailable" } };
    return { data: undefined };
  });
  renderSystem("server");
  fireEvent.click(await screen.findByRole("tab", { name: "System" }));
  expect(await screen.findByText("sqlite")).toBeTruthy();
  expect(
    await screen.findByText("Could not load effective configuration."),
  ).toBeTruthy();
});

it("reloads effective configuration from the System refresh action", async () => {
  mockConfigSystem();
  renderSystem("server");
  await screen.findByText("Effective configuration");
  fireEvent.click(await screen.findByRole("tab", { name: "Workspace" }));
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(([path]) => path === "/system/config"),
    ).toHaveLength(2),
  );
  await vi.waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(
        ([path]) => path === "/system/config/sources",
      ),
    ).toHaveLength(2),
  );
  expect(
    screen
      .getByRole("tab", { name: "Workspace" })
      .getAttribute("aria-selected"),
  ).toBe("true");
});

function mockAddSystem(
  capabilities: string[] = [
    "sessions",
    "backends",
    "system-configuration",
    "system-configuration-write",
    "openrouter-backend",
    "opencode-backend",
  ],
  configuration: components["schemas"]["SystemConfig"] = {
    managed_path: "aodev.toml",
    options: [],
  },
  etag = '"rev-1"',
  runningIds: string[] = [],
) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: { implementation: "aodev", version: "1.0", capabilities },
      };
    if (path === "/backends")
      return {
        data: { backends: runningIds.map((id) => ({ id, kind: "ollama" })) },
      };
    if (path === "/system/config")
      return {
        data: configuration,
        response: new Response(null, { headers: { ETag: etag } }),
      };
    return { data: undefined };
  });
}

/** Opens the Add dialog once the managed revision has loaded. */
async function openAddDialog() {
  const trigger = await screen.findByRole("button", { name: "Add backend" });
  await vi.waitFor(() =>
    expect((trigger as HTMLButtonElement).disabled).toBe(false),
  );
  fireEvent.click(trigger);
  return await screen.findByRole("dialog", { name: "Add a backend" });
}

it("offers the Add backend action on the list when managed editing is available", async () => {
  mockAddSystem();
  renderSystem("backends");
  expect(
    await screen.findByRole("button", { name: "Add backend" }),
  ).toBeTruthy();
});

it("hides the Add action and explains the file-based path without write capability", async () => {
  mockAddSystem(["sessions", "backends", "system-configuration"]);
  renderSystem("backends");
  expect(screen.queryByRole("button", { name: "Add backend" })).toBeNull();
  expect(
    await screen.findByText(/Add a backend entry to your configuration file/),
  ).toBeTruthy();
  expect(await screen.findByText(/\[\[backends\]\]/)).toBeTruthy();
});

it("keeps the file-based path when the server rejects a write as read-only", async () => {
  mockAddSystem();
  mocks.patch.mockResolvedValue({
    error: {
      type: "about:blank",
      title: "Managed configuration is read-only",
      status: 403,
      code: "config_read_only",
    },
    response: new Response(null, { status: 403 }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "new-one" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "stub" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByRole("button", { name: "Add backend" })).toBeNull();
  expect(
    await screen.findByText(/Add a backend entry to your configuration file/),
  ).toBeTruthy();
  expect(await screen.findByText(/\[\[backends\]\]/)).toBeTruthy();
});

it("shows the per-kind fields in the Add dialog", async () => {
  mockAddSystem();
  renderSystem("backends");
  const dialog = await openAddDialog();
  const actions = dialog.querySelector(".final-actions") as HTMLElement;
  expect(
    within(actions)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Add", "Cancel"]);
  expect(within(dialog).queryByLabelText("base_url")).toBeNull();

  const kindSelect = within(dialog).getByLabelText("Kind");
  fireEvent.change(kindSelect, { target: { value: "stub" } });
  expect(within(dialog).getByLabelText("name")).toBeTruthy();
  expect(within(dialog).queryByLabelText("n_ctx")).toBeNull();

  fireEvent.change(kindSelect, { target: { value: "ollama" } });
  expect(within(dialog).getByLabelText("base_url")).toBeTruthy();
  expect(within(dialog).getByLabelText("options")).toBeTruthy();
  expect(within(dialog).queryByLabelText("n_ctx")).toBeNull();

  fireEvent.change(kindSelect, { target: { value: "llamacpp" } });
  expect(within(dialog).getByLabelText("model_path")).toBeTruthy();
  expect(
    within(dialog).getByRole("switch", { name: "supports_tools" }),
  ).toBeTruthy();
  expect(within(dialog).queryByLabelText("base_url")).toBeNull();

  fireEvent.change(kindSelect, { target: { value: "apple-fm" } });
  expect(within(dialog).getByLabelText("max_sessions")).toBeTruthy();
  expect(within(dialog).queryByLabelText("model_path")).toBeNull();

  fireEvent.change(kindSelect, { target: { value: "reflection" } });
  expect(
    within(dialog).getByRole("radio", { name: "Environment variable" }),
  ).toBeTruthy();
  expect(
    within(dialog).getByLabelText("Environment variable name"),
  ).toBeTruthy();
  expect(within(dialog).queryByLabelText("max_sessions")).toBeNull();
});

it("offers the openrouter kind only when the server advertises the capability", async () => {
  mockAddSystem([
    "sessions",
    "backends",
    "system-configuration",
    "system-configuration-write",
  ]);
  renderSystem("backends");
  let dialog = await openAddDialog();
  expect(
    within(dialog).queryByRole("option", { name: "openrouter" }),
  ).toBeNull();

  cleanup();
  mockAddSystem();
  renderSystem("backends");
  dialog = await openAddDialog();
  expect(
    within(dialog).getByRole("option", { name: "openrouter" }),
  ).toBeTruthy();
});

it("offers the opencode kind only when the server advertises the capability", async () => {
  mockAddSystem([
    "sessions",
    "backends",
    "system-configuration",
    "system-configuration-write",
  ]);
  renderSystem("backends");
  let dialog = await openAddDialog();
  expect(within(dialog).queryByRole("option", { name: "opencode" })).toBeNull();

  cleanup();
  mockAddSystem();
  renderSystem("backends");
  dialog = await openAddDialog();
  expect(within(dialog).getByRole("option", { name: "opencode" })).toBeTruthy();
});

it("validates the backend id before staging anything", async () => {
  mockAddSystem(
    undefined,
    {
      managed_path: "aodev.toml",
      options: [
        {
          key: ["backends", "model"],
          backend_id: "local",
          value: "old",
          source: "default",
        },
      ],
    },
    '"rev-1"',
    ["running-one"],
  );
  renderSystem("backends");
  const dialog = await openAddDialog();
  const idInput = within(dialog).getByLabelText(
    "Backend id",
  ) as HTMLInputElement;
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "stub" },
  });

  fireEvent.change(idInput, { target: { value: "bad id!" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  expect(
    await within(dialog).findByText(
      /Use letters, numbers, dashes and underscores only/,
    ),
  ).toBeTruthy();
  expect(mocks.patch).not.toHaveBeenCalled();

  // A pending configuration entry keeps its id reserved.
  fireEvent.change(idInput, { target: { value: "local" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  expect(await within(dialog).findByText(/already exists/)).toBeTruthy();
  expect(mocks.patch).not.toHaveBeenCalled();

  // A running backend keeps its id reserved too.
  fireEvent.change(idInput, { target: { value: "running-one" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  expect(await within(dialog).findByText(/already exists/)).toBeTruthy();
  expect(mocks.patch).not.toHaveBeenCalled();
});

it("stages a new backend in one revision-checked write and selects it", async () => {
  const base: components["schemas"]["SystemConfig"] = {
    managed_path: "aodev.toml",
    options: [],
  };
  const created: components["schemas"]["SystemConfig"] = {
    managed_path: "aodev.toml",
    options: [
      {
        key: ["kind"],
        backend_id: "new-backend",
        value: null,
        source: "default",
        pending_value: "ollama",
      },
      {
        key: ["base_url"],
        backend_id: "new-backend",
        value: null,
        source: "default",
        pending_value: "http://localhost:11434",
      },
    ],
  };
  let reads = 0;
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: [
            "sessions",
            "backends",
            "system-configuration",
            "system-configuration-write",
          ],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return ++reads === 1
        ? configResponse(base, '"rev-1"')
        : configResponse(created, '"rev-2"');
    return { data: undefined };
  });
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "new-backend" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "ollama" },
  });
  fireEvent.change(within(dialog).getByLabelText("base_url"), {
    target: { value: "http://localhost:11434" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));

  await vi.waitFor(() =>
    expect(window.location.hash).toBe("#/system/backends/new-backend"),
  );
  expect(mocks.patch).toHaveBeenCalledTimes(1);
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: {
      backends: [
        {
          id: "new-backend",
          kind: "ollama",
          base_url: "http://localhost:11434",
        },
      ],
    },
  });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(await screen.findByRole("link", { name: /new-backend/ })).toBeTruthy();
  expect(await screen.findByText("Staged changes")).toBeTruthy();
  expect(await screen.findByText(/staged for restart/)).toBeTruthy();
  // The selected backend shows its staged settings in the detail pane.
  expect(
    await screen.findByRole("heading", { name: "Backend: new-backend" }),
  ).toBeTruthy();
  expect(
    (await screen.findAllByText(/Pending restart/)).length,
  ).toBeGreaterThan(0);
});

it("stages an OpenRouter backend with an environment reference", async () => {
  mockAddSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "openrouter" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "openrouter" },
  });
  const envInput = within(dialog).getByLabelText(
    "Environment variable name",
  ) as HTMLInputElement;
  expect(envInput.value).toBe("OPENROUTER_API_KEY");
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: {
      backends: [
        {
          id: "openrouter",
          kind: "openrouter",
          api_key_env: "OPENROUTER_API_KEY",
        },
      ],
    },
  });
});

it("stages an OpenCode backend with an environment reference and model", async () => {
  mockAddSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "opencode" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "opencode" },
  });
  const envInput = within(dialog).getByLabelText(
    "Environment variable name",
  ) as HTMLInputElement;
  expect(envInput.value).toBe("OPENCODE_API_KEY");
  fireEvent.change(within(dialog).getByLabelText("model"), {
    target: { value: "deepseek-v4.1-flash" },
  });
  fireEvent.change(within(dialog).getByLabelText("base_url"), {
    target: { value: "https://opencode.ai/inference/go" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: {
      backends: [
        {
          id: "opencode",
          kind: "opencode",
          base_url: "https://opencode.ai/inference/go",
          model: "deepseek-v4.1-flash",
          api_key_env: "OPENCODE_API_KEY",
        },
      ],
    },
  });
});

it("stages an OpenCode backend with a direct API key", async () => {
  mockAddSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "opencode-direct" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "opencode" },
  });
  fireEvent.click(
    within(dialog).getByRole("radio", { name: "Direct API key" }),
  );
  fireEvent.change(within(dialog).getByLabelText("API key"), {
    target: { value: "oc-test-key" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: {
      backends: [
        { id: "opencode-direct", kind: "opencode", api_key: "oc-test-key" },
      ],
    },
  });
});

it("stages a backend with a direct API key", async () => {
  mockAddSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "openrouter" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "openrouter" },
  });
  fireEvent.click(
    within(dialog).getByRole("radio", { name: "Direct API key" }),
  );
  fireEvent.change(within(dialog).getByLabelText("API key"), {
    target: { value: "sk-or-v1-test" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: {
      backends: [
        { id: "openrouter", kind: "openrouter", api_key: "sk-or-v1-test" },
      ],
    },
  });
});

it("reports a validation problem beside the offending field", async () => {
  mockAddSystem();
  mocks.patch.mockResolvedValue({
    error: {
      type: "about:blank",
      title: "Invalid configuration patch",
      status: 400,
      code: "validation_error",
      errors: ["backends.new-backend.base_url"],
    },
    response: new Response(null, { status: 400 }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "new-backend" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "ollama" },
  });
  fireEvent.change(within(dialog).getByLabelText("base_url"), {
    target: { value: "http://localhost:11434" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(
    await within(dialog).findByText("The configuration value is invalid."),
  ).toBeTruthy();

  const field = within(dialog).getByLabelText("base_url") as HTMLInputElement;
  expect(field.getAttribute("aria-invalid")).toBe("true");
  const describedBy = field.getAttribute("aria-describedby");
  expect(describedBy).toBe("backend-add-base_url-error");
  expect(document.getElementById(describedBy as string)?.textContent).toBe(
    "The configuration value is invalid.",
  );
  // The entered values are kept so the user can correct them.
  expect(
    (within(dialog).getByLabelText("Backend id") as HTMLInputElement).value,
  ).toBe("new-backend");
  expect(screen.getByRole("dialog", { name: "Add a backend" })).toBeTruthy();
});

it("reports a stale revision when the PATCH conflicts", async () => {
  mockAddSystem();
  mocks.patch.mockResolvedValue({
    error: {
      type: "about:blank",
      title: "Managed configuration revision did not match",
      status: 412,
      code: "config_conflict",
    },
    response: new Response(null, { status: 412 }),
  });
  renderSystem("backends");
  const dialog = await openAddDialog();
  fireEvent.change(within(dialog).getByLabelText("Backend id"), {
    target: { value: "new-backend" },
  });
  fireEvent.change(within(dialog).getByLabelText("Kind"), {
    target: { value: "stub" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(
    await within(dialog).findByText(/The configuration changed elsewhere/),
  ).toBeTruthy();
  expect(screen.getByRole("dialog", { name: "Add a backend" })).toBeTruthy();
});

function mockBackendListSystem() {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: ["system-configuration", "system-configuration-write"],
        },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return configResponse({
        managed_path: "aodev.toml",
        options: [
          {
            key: ["backends", "name"],
            backend_id: "primary",
            value: "Main model",
            source: "default",
          },
          {
            key: ["backends", "enabled"],
            backend_id: "primary",
            value: true,
            source: "default",
          },
          {
            key: ["backends", "enabled"],
            backend_id: "backup",
            value: false,
            source: "managed",
            pending_value: true,
          },
        ],
      });
    return { data: undefined };
  });
}

it("shows backend list rows with name, enabled state and pending markers", async () => {
  mockBackendListSystem();
  renderSystem("backends");

  const primary = await screen.findByRole("link", { name: /Main model/ });
  expect(primary.getAttribute("href")).toBe("#/system/backends/primary");
  expect(primary.textContent).toContain("primary");
  // The enabled state is a status dot before the name, labelled for readers.
  expect(primary.querySelector(".backend-list-main")?.firstElementChild).toBe(
    primary.querySelector(".status-dot-ok"),
  );
  expect(primary.querySelector(".status-dot-ok")).toBeTruthy();
  expect(primary.textContent).toContain("Enabled");
  expect(primary.querySelector(".badge")).toBeNull();

  const backup = screen.getByRole("link", { name: /backup/ });
  expect(backup.getAttribute("href")).toBe("#/system/backends/backup");
  expect(backup.querySelector(".backend-list-main")?.firstElementChild).toBe(
    backup.querySelector(".status-dot-error"),
  );
  expect(backup.querySelector(".status-dot-error")).toBeTruthy();
  expect(backup.textContent).toContain("Disabled");
  expect(backup.textContent).toContain("Staged changes");
});

it("selecting a backend list entry updates the route and shows its settings", async () => {
  mockBackendListSystem();
  renderSystem("backends");

  const primary = await screen.findByRole("link", { name: /Main model/ });
  expect(
    screen.queryByRole("button", { name: "Edit backends.enabled" }),
  ).toBeNull();
  fireEvent.click(primary);
  expect(window.location.hash).toBe("#/system/backends/primary");
  expect(
    await screen.findByRole("button", { name: "Edit backends.enabled" }),
  ).toBeTruthy();
  expect(primary.getAttribute("aria-current")).toBe("true");
  expect(
    screen.getByRole("link", { name: /backup/ }).getAttribute("aria-current"),
  ).toBeNull();
});

it("filters the backend list, clears the filter and stays operable with many entries", async () => {
  const options = Array.from({ length: 30 }, (_, index) => ({
    key: ["backends", "enabled"],
    backend_id: `backend-${String(index + 1).padStart(2, "0")}`,
    value: index % 2 === 0,
    source: "default",
  }));
  mockConfigSystem(undefined, { managed_path: "aodev.toml", options });
  renderSystem("backends");
  const backendLinks = () =>
    screen
      .queryAllByRole("link")
      .filter((link) =>
        link.getAttribute("href")?.startsWith("#/system/backends/"),
      );

  expect(await screen.findByRole("link", { name: /backend-01/ })).toBeTruthy();
  expect(backendLinks()).toHaveLength(30);

  fireEvent.change(screen.getByLabelText("Filter backends"), {
    target: { value: "backend-1" },
  });
  expect(backendLinks()).toHaveLength(10);
  expect(screen.queryByRole("link", { name: /backend-02/ })).toBeNull();

  fireEvent.change(screen.getByLabelText("Filter backends"), {
    target: { value: "backend-05" },
  });
  expect(backendLinks()).toHaveLength(1);
  fireEvent.click(screen.getByRole("link", { name: /backend-05/ }));
  expect(window.location.hash).toBe("#/system/backends/backend-05");
  expect(
    await screen.findByRole("button", { name: "Edit backends.enabled" }),
  ).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Filter backends"), {
    target: { value: "no-such-backend" },
  });
  expect(screen.getByText("No backends match the filter.")).toBeTruthy();
  expect(backendLinks()).toHaveLength(0);

  fireEvent.change(screen.getByLabelText("Filter backends"), {
    target: { value: "" },
  });
  expect(backendLinks()).toHaveLength(30);
});

it("prompts for a selection on the backends tab and deep links to a backend", async () => {
  mockConfigSystem();
  renderSystem("backends");
  expect(
    await screen.findByText(
      "Select a backend from the list to see its settings.",
    ),
  ).toBeTruthy();
  // No settings are shown before a selection is made.
  expect(
    screen.queryByRole("button", { name: "Edit backends.model" }),
  ).toBeNull();
  expect(screen.queryByText("old")).toBeNull();

  cleanup();
  mockConfigSystem();
  renderSystem("backends", "local");
  expect(
    await screen.findByRole("button", { name: "Edit backends.model" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("tab", { name: /Backends/ }).getAttribute("aria-selected"),
  ).toBe("true");
  expect(
    screen.getByRole("link", { name: /local/ }).getAttribute("aria-current"),
  ).toBe("true");
});

it("explains an unknown backend id and keeps the list usable", async () => {
  mockConfigSystem();
  renderSystem("backends", "ghost");
  expect(
    await screen.findByRole("heading", { name: "Backend not found" }),
  ).toBeTruthy();
  expect(screen.getByText(/not in the list/)).toBeTruthy();
  expect(
    screen.queryByRole("button", { name: "Edit backends.model" }),
  ).toBeNull();
  expect(screen.getByRole("link", { name: /local/ })).toBeTruthy();

  fireEvent.click(screen.getByRole("link", { name: /local/ }));
  expect(
    await screen.findByRole("button", { name: "Edit backends.model" }),
  ).toBeTruthy();
  expect(
    screen.queryByRole("heading", { name: "Backend not found" }),
  ).toBeNull();
});

it("resizes the backend list with the keyboard and restores the automatic width", async () => {
  window.localStorage.removeItem("aodev.backendListWidth");
  mockBackendListSystem();
  renderSystem("backends");
  const resizer = await screen.findByRole("separator", {
    name: "Resize backend list",
  });
  expect(resizer.getAttribute("tabindex")).toBe("0");
  const layout = resizer.parentElement;
  expect(layout?.getAttribute("style") ?? "").not.toContain(
    "--backend-list-width",
  );

  fireEvent.keyDown(resizer, { key: "ArrowRight" });
  expect(layout?.getAttribute("style")).toContain(
    "--backend-list-width: 120px",
  );
  expect(window.localStorage.getItem("aodev.backendListWidth")).toBe("120");

  fireEvent.keyDown(resizer, { key: "ArrowRight" });
  fireEvent.keyDown(resizer, { key: "ArrowRight" });
  expect(layout?.getAttribute("style")).toContain(
    "--backend-list-width: 152px",
  );
  fireEvent.keyDown(resizer, { key: "ArrowLeft" });
  expect(layout?.getAttribute("style")).toContain(
    "--backend-list-width: 136px",
  );

  fireEvent.keyDown(resizer, { key: "Home" });
  expect(layout?.getAttribute("style") ?? "").not.toContain(
    "--backend-list-width",
  );
  expect(window.localStorage.getItem("aodev.backendListWidth")).toBeNull();

  fireEvent.keyDown(resizer, { key: "ArrowRight" });
  fireEvent.doubleClick(resizer);
  expect(layout?.getAttribute("style") ?? "").not.toContain(
    "--backend-list-width",
  );
});

it("restores a remembered backend list width on the next visit", async () => {
  window.localStorage.setItem("aodev.backendListWidth", "200");
  mockBackendListSystem();
  renderSystem("backends");
  const resizer = await screen.findByRole("separator", {
    name: "Resize backend list",
  });
  expect(resizer.getAttribute("aria-valuenow")).toBe("200");
  expect(resizer.parentElement?.getAttribute("style")).toContain(
    "--backend-list-width: 200px",
  );
});

it("groups the selected backend's fields into titled sections with unknown fields in Advanced", async () => {
  mockConfigSystem(undefined, {
    managed_path: null,
    options: [
      {
        key: ["backends", "model"],
        backend_id: "local",
        value: "m",
        source: "default",
      },
      {
        key: ["backends", "name"],
        backend_id: "local",
        value: "Local",
        source: "default",
      },
      {
        key: ["backends", "n_ctx"],
        backend_id: "local",
        value: 4096,
        source: "default",
      },
      {
        key: ["backends", "base_url"],
        backend_id: "local",
        value: "http://localhost",
        source: "default",
      },
      {
        key: ["weird_field"],
        backend_id: "local",
        value: "w",
        source: "default",
      },
      {
        key: ["backends", "enabled"],
        backend_id: "local",
        value: true,
        source: "default",
      },
    ],
  });
  renderSystem("backends", "local");

  const headings = await screen.findAllByRole("heading", { level: 4 });
  expect(headings.map((heading) => heading.textContent)).toEqual([
    "Identity",
    "Connection",
    "Model",
  ]);
  const pane = screen.getByRole("heading", { name: "Backend: local" })
    .parentElement as HTMLElement;
  const labels = [...pane.querySelectorAll(".config-option strong")].map(
    (strong) => strong.textContent,
  );
  expect(labels).toEqual([
    "backends › name",
    "backends › enabled",
    "backends › base_url",
    "backends › model",
    "backends › n_ctx",
    "weird_field",
  ]);
  const advanced = screen.getByRole("button", { name: "Advanced" });
  expect(advanced.getAttribute("aria-expanded")).toBe("false");
  expect(advanced.getAttribute("aria-controls")).toBe(
    "backend-advanced-fields",
  );
  const fields = document.getElementById("backend-advanced-fields");
  expect(fields?.hasAttribute("hidden")).toBe(true);
});

it("expands and collapses the Advanced section with the keyboard", async () => {
  mockConfigSystem(undefined, {
    managed_path: null,
    options: [
      {
        key: ["backends", "n_ctx"],
        backend_id: "local",
        value: 4096,
        source: "default",
      },
      {
        key: ["backends", "name"],
        backend_id: "local",
        value: "Local",
        source: "default",
      },
    ],
  });
  const user = userEvent.setup();
  renderSystem("backends", "local");

  const toggle = await screen.findByRole("button", { name: "Advanced" });
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  expect(
    screen.queryByRole("button", { name: "Edit backends.n_ctx" }),
  ).toBeNull();

  toggle.focus();
  await user.keyboard("{Enter}");
  expect(toggle.getAttribute("aria-expanded")).toBe("true");
  expect(
    screen.getByRole("button", { name: "Edit backends.n_ctx" }),
  ).toBeTruthy();

  await user.keyboard("{Enter}");
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  expect(
    screen.queryByRole("button", { name: "Edit backends.n_ctx" }),
  ).toBeNull();
});

/**
 * Stateful fixtures for the Remove flow. The PATCH mock applies the removal
 * to the snapshot like the server does: nulled rows leave the entry, an entry
 * with nothing managed left is a no-op that keeps the revision.
 */
function mockRemoveSystem(
  initialOptions: components["schemas"]["SystemConfigOption"][],
  runningIds: string[],
) {
  let options = initialOptions;
  let revision = '"rev-1"';
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "aodev",
          version: "1.0",
          capabilities: [
            "sessions",
            "backends",
            "system-configuration",
            "system-configuration-write",
          ],
        },
      };
    if (path === "/backends")
      return {
        data: { backends: runningIds.map((id) => ({ id, kind: "ollama" })) },
      };
    if (path === "/system/config")
      return {
        data: { managed_path: "aodev.toml", options },
        response: new Response(null, { headers: { ETag: revision } }),
      };
    if (path === "/backends/{backend_id}")
      return {
        data: undefined,
        error: {
          type: "about:blank",
          title: "Backend not found",
          status: 404,
          code: "backend_not_found",
        },
        response: new Response(null, { status: 404 }),
      };
    return { data: undefined };
  });
  mocks.patch.mockImplementation(
    async (
      _path: string,
      args: { body: { backends: Record<string, unknown>[] } },
    ) => {
      const entry = args.body.backends[0];
      const id = String(entry.id);
      const nullsKey = (row: components["schemas"]["SystemConfigOption"]) =>
        row.backend_id === id && Object.hasOwn(entry, String(row.key.at(-1)));
      // Only the managed contribution of the entry is removed: managed rows
      // and staged rows without a startup value behind them.
      const contributed = options.filter(
        (row) =>
          nullsKey(row) &&
          (row.source === "managed" ||
            (row.value === null && Object.hasOwn(row, "pending_value"))),
      );
      if (contributed.length === 0) {
        return {
          data: { changes: [] },
          response: new Response(null, { headers: { ETag: revision } }),
        };
      }
      const dropped = new Set(contributed);
      options = options.filter((row) => !dropped.has(row));
      revision = '"rev-2"';
      return {
        data: {
          changes: contributed.map((row) => ({
            key: row.key,
            backend_id: row.backend_id,
            stored_value: null,
            effective_value: row.value,
            restart_required: true,
          })),
        },
        response: new Response(null, { headers: { ETag: revision } }),
      };
    },
  );
}

/** Opens the Remove confirmation from a list row's actions menu. */
async function openRemoveDialog(
  user: ReturnType<typeof userEvent.setup>,
  backendName: string,
) {
  await user.click(
    await screen.findByRole("button", { name: `Actions for ${backendName}` }),
  );
  await user.click(await screen.findByRole("menuitem", { name: "Remove" }));
  return await screen.findByRole("dialog", { name: `Remove ${backendName}?` });
}

it("stages the removal of a managed backend and surfaces it on the entry and detail", async () => {
  mockRemoveSystem(
    [
      {
        key: ["backends", "kind"],
        backend_id: "added-one",
        value: "ollama",
        source: "managed",
      },
      {
        key: ["backends", "base_url"],
        backend_id: "added-one",
        value: "http://localhost:11434",
        source: "managed",
      },
    ],
    [],
  );
  const user = userEvent.setup();
  renderSystem("backends", "added-one");
  expect(
    await screen.findByRole("heading", { name: "Backend: added-one" }),
  ).toBeTruthy();
  expect(screen.queryByText(/staged for restart/)).toBeNull();

  const dialog = await openRemoveDialog(user, "added-one");
  expect(
    within(dialog).getByText(
      /Stages the removal of this backend's managed settings/,
    ),
  ).toBeTruthy();
  expect(within(dialog).queryByText(/also supplies this backend/)).toBeNull();

  await user.click(within(dialog).getByRole("button", { name: "Remove" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: { backends: [{ id: "added-one", kind: null, base_url: null }] },
  });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(await screen.findByText("Staged changes")).toBeTruthy();
  expect(
    await screen.findByText("2 configuration options are staged for restart."),
  ).toBeTruthy();
  expect(
    await screen.findByText(
      "Removal staged. This backend's managed settings are removed after a server restart.",
    ),
  ).toBeTruthy();
  expect(
    screen.getByRole("heading", { name: "Backend: added-one" }),
  ).toBeTruthy();
});

it("offers both dialog variants and cancels without staging anything", async () => {
  mockRemoveSystem(
    [
      {
        key: ["backends", "kind"],
        backend_id: "staged-new",
        value: null,
        source: "default",
        pending_value: "llamacpp",
      },
      {
        key: ["backends", "model_path"],
        backend_id: "staged-new",
        value: null,
        source: "default",
        pending_value: "/models/model.gguf",
      },
      {
        key: ["backends", "kind"],
        backend_id: "stub",
        value: "stub",
        source: "default",
      },
      {
        key: ["backends", "name"],
        backend_id: "stub",
        value: "Stub",
        source: "default",
      },
    ],
    ["staged-new", "stub"],
  );
  const user = userEvent.setup();
  renderSystem("backends", "stub");
  expect(
    await screen.findByText("2 configuration options are staged for restart."),
  ).toBeTruthy();

  // A backend built only from staged managed settings uses the removal copy.
  const stagedDialog = await openRemoveDialog(user, "staged-new");
  expect(
    within(stagedDialog).getByText(
      /Stages the removal of this backend's managed settings/,
    ),
  ).toBeTruthy();
  await user.click(
    within(stagedDialog).getByRole("button", { name: "Cancel" }),
  );
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(mocks.patch).not.toHaveBeenCalled();

  // A defaults-supplied backend explains that it stays and offers the switch.
  const stubDialog = await openRemoveDialog(user, "Stub");
  expect(
    within(stubDialog).getByText(
      /Built-in defaults or a configuration file also supplies this backend/,
    ),
  ).toBeTruthy();
  expect(within(stubDialog).getByText(/enabled switch/)).toBeTruthy();
  await user.click(within(stubDialog).getByRole("button", { name: "Cancel" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  // Nothing was staged: the list and the detail are unchanged.
  expect(mocks.patch).not.toHaveBeenCalled();
  expect(screen.getByRole("link", { name: /staged-new/ })).toBeTruthy();
  expect(screen.getByRole("link", { name: /Stub/ })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Backend: stub" })).toBeTruthy();
  expect(
    screen.getByText("2 configuration options are staged for restart."),
  ).toBeTruthy();
});

it("removes only the managed settings of a defaults-supplied backend", async () => {
  mockRemoveSystem(
    [
      {
        key: ["backends", "kind"],
        backend_id: "stub",
        value: "stub",
        source: "default",
      },
      {
        key: ["backends", "name"],
        backend_id: "stub",
        value: "Stub",
        source: "default",
      },
    ],
    ["stub"],
  );
  const user = userEvent.setup();
  renderSystem("backends", "stub");

  const dialog = await openRemoveDialog(user, "Stub");
  await user.click(within(dialog).getByRole("button", { name: "Remove" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual({
    params: { header: { "If-Match": '"rev-1"' } },
    body: { backends: [{ id: "stub", kind: null, name: null }] },
  });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  // The backend remains configured from its other source.
  expect(screen.getByRole("link", { name: /Stub/ })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Backend: stub" })).toBeTruthy();
  expect(screen.queryByText(/staged for restart/)).toBeNull();
});

it("keeps the removal dialog open on a revision conflict and retries", async () => {
  mockRemoveSystem(
    [
      {
        key: ["backends", "kind"],
        backend_id: "added-one",
        value: "ollama",
        source: "managed",
      },
    ],
    ["added-one"],
  );
  mocks.patch.mockResolvedValueOnce({
    error: {
      type: "about:blank",
      title: "Revision mismatch",
      status: 412,
      code: "stale_revision",
    },
    response: new Response(null, { status: 412 }),
  });
  const user = userEvent.setup();
  renderSystem("backends");

  const dialog = await openRemoveDialog(user, "added-one");
  await user.click(within(dialog).getByRole("button", { name: "Remove" }));
  const alert = await within(dialog).findByRole("alert");
  expect(alert.textContent).toBe(
    "The configuration changed elsewhere. Reload and try again.",
  );
  expect(screen.queryByRole("dialog")).toBeTruthy();
  // The managed revision was reloaded so the next attempt can succeed.
  await vi.waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(([path]) => path === "/system/config"),
    ).toHaveLength(2),
  );

  await user.click(within(dialog).getByRole("button", { name: "Remove" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(2));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(await screen.findByText("Staged changes")).toBeTruthy();
});

it("switches to the file-based path when a removal is read-only", async () => {
  mockRemoveSystem(
    [
      {
        key: ["backends", "kind"],
        backend_id: "added-one",
        value: "ollama",
        source: "managed",
      },
    ],
    ["added-one"],
  );
  mocks.patch.mockResolvedValue({
    error: {
      type: "about:blank",
      title: "Managed configuration is read-only",
      status: 403,
      code: "config_read_only",
    },
    response: new Response(null, { status: 403 }),
  });
  const user = userEvent.setup();
  renderSystem("backends");

  const dialog = await openRemoveDialog(user, "added-one");
  await user.click(within(dialog).getByRole("button", { name: "Remove" }));
  await vi.waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(
    await screen.findByText(
      "Managed configuration is read-only for this server run.",
    ),
  ).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add backend" })).toBeNull();
  expect(
    await screen.findByText(/Add a backend entry to your configuration file/),
  ).toBeTruthy();
  expect(await screen.findByText(/\[\[backends\]\]/)).toBeTruthy();
});

it("browses read-only documentation and restores stored filters", async () => {
  const storedEntry = {
    id: "stored-1",
    text: "remember this result",
    scope: { kind: "project", binding_id: "p-1" },
    source: { agent_id: "a-1", session_id: "s-1" },
    metadata: {},
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    deleted_at: null,
    origin: "stored",
    audiences: [],
    document: null,
    heading: null,
  };
  const documentationEntries = [
    {
      id: "doc-1",
      text: "User documentation body",
      scope: { kind: "system", binding_id: null },
      source: { agent_id: null, session_id: null },
      metadata: {},
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      deleted_at: null,
      origin: "built-in",
      audiences: ["user"],
      document: "README.md",
      heading: "README > Try the project",
    },
    {
      id: "doc-2",
      text: "Developer documentation body",
      scope: { kind: "system", binding_id: null },
      source: { agent_id: null, session_id: null },
      metadata: {},
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      deleted_at: null,
      origin: "built-in",
      audiences: ["developer"],
      document: "AGENTS.md",
      heading: "AGENTS > Layout",
    },
  ];
  const calls: Array<{ path: string; options?: unknown }> = [];
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: {
        params?: { query?: Record<string, unknown> };
      },
    ) => {
      calls.push({ path, options });
      if (path === "/info")
        return {
          data: {
            implementation: "test",
            version: "1.0",
            capabilities: [
              "sessions",
              "memory",
              "memory-scope-filter",
              "built-in-documentation",
            ],
          },
        };
      if (path === "/backends") return { data: { backends: [] } };
      if (path === "/memory/stats")
        return {
          data: {
            total_entries: 1,
            deleted_entries: 0,
            by_scope: {
              system: 0,
              workspace: 0,
              project: 1,
              agent: 0,
              user: 0,
            },
            by_project: { "p-1": 1 },
            last_write_at: null,
            storage_location: "/tmp/memory.db",
            storage_size_bytes: 12,
            documentation: {
              available: true,
              total_chunks: 3,
              by_audience: { user: 2, developer: 1 },
            },
          },
        };
      const query = options?.params?.query ?? {};
      if (path === "/memory/entries/{entry_id}") {
        return {
          data: documentationEntries.find((entry) => entry.id === "doc-1"),
        };
      }
      if (path === "/memory/entries") {
        if (query.origin === "built-in") {
          const audience = query.audience;
          return {
            data: {
              items:
                audience === "user"
                  ? [documentationEntries[0]]
                  : documentationEntries,
              cursor: null,
            },
          };
        }
        return { data: { items: [storedEntry], cursor: null } };
      }
      if (path === "/memory/search") {
        return {
          data: {
            items:
              query.origin === "built-in"
                ? documentationEntries
                : [storedEntry],
          },
        };
      }
      return { data: undefined };
    },
  );

  renderSystem("memory");
  await screen.findByText("/tmp/memory.db");
  expect(await screen.findByText("Built-in documentation")).toBeTruthy();
  expect(screen.getByText("user: 2, developer: 1")).toBeTruthy();
  expect(await screen.findByText("remember this result")).toBeTruthy();
  expect(screen.getByLabelText("Memory source")).toHaveProperty(
    "value",
    "stored",
  );
  expect(
    (
      screen.getByRole("switch", {
        name: "Include deleted",
      }) as HTMLInputElement
    ).checked,
  ).toBe(false);

  fireEvent.change(screen.getByLabelText("Scope kind"), {
    target: { value: "project" },
  });
  fireEvent.change(screen.getByLabelText("Binding ID"), {
    target: { value: "p-1" },
  });
  fireEvent.click(screen.getByLabelText("Include deleted"));
  fireEvent.change(screen.getByLabelText("Memory source"), {
    target: { value: "documentation" },
  });
  await screen.findByText("User documentation body");
  expect(screen.queryByText("remember this result")).toBeNull();
  expect(screen.queryByLabelText("Include deleted")).toBeNull();
  expect(
    screen.getByText(/Stored-memory filters do not apply to documentation/),
  ).toBeTruthy();
  expect(screen.getByText(/README.md — README > Try the project/)).toBeTruthy();

  const documentationCall = calls
    .filter(
      (call) =>
        call.path === "/memory/entries" &&
        (call.options as { params?: { query?: Record<string, unknown> } })
          ?.params?.query?.origin === "built-in",
    )
    .at(-1);
  expect(documentationCall).toBeTruthy();
  const documentationQuery = (
    documentationCall?.options as {
      params?: { query?: Record<string, unknown> };
    }
  )?.params?.query;
  expect(documentationQuery).toMatchObject({
    origin: "built-in",
    audience: "all",
  });
  expect(documentationQuery).not.toHaveProperty("scope_kind");
  expect(documentationQuery).not.toHaveProperty("include_deleted");
  expect(documentationQuery?.cursor).toBeUndefined();

  fireEvent.change(screen.getByLabelText("Documentation audience"), {
    target: { value: "user" },
  });
  await vi.waitFor(() =>
    expect(
      calls.filter(
        (call) =>
          call.path === "/memory/entries" &&
          (call.options as { params?: { query?: Record<string, unknown> } })
            ?.params?.query?.audience === "user",
      ).length,
    ).toBeGreaterThan(0),
  );

  fireEvent.click(
    await screen.findByRole("button", { name: "User documentation body" }),
  );
  expect(await screen.findByText(/Origin:/)).toBeTruthy();
  expect(
    within(
      screen.getByRole("region", { name: "Memory entry details" }),
    ).getByText(/README > Try the project/),
  ).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Mark as deleted" })).toBeNull();

  fireEvent.change(screen.getByLabelText("Memory source"), {
    target: { value: "stored" },
  });
  await screen.findByText("remember this result");
  expect((screen.getByLabelText("Binding ID") as HTMLInputElement).value).toBe(
    "p-1",
  );
  expect(
    (screen.getByLabelText("Include deleted") as HTMLInputElement).checked,
  ).toBe(true);
  const restored = calls
    .filter(
      (call) =>
        call.path === "/memory/entries" &&
        (call.options as { params?: { query?: Record<string, unknown> } })
          ?.params?.query?.origin !== "built-in",
    )
    .at(-1);
  expect(
    (restored?.options as { params?: { query?: Record<string, unknown> } })
      ?.params?.query,
  ).toMatchObject({
    scope_kind: "project",
    scope_id: "p-1",
    include_deleted: true,
  });
});
