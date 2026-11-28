// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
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

function renderSystem(section?: string) {
  return render(<System connection={connection} section={section} />);
}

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
  configuration = configData,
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
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  fireEvent.click(screen.getByRole("button", { name: "Mark as deleted" }));
  expect(mocks.delete).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  mocks.delete.mockResolvedValue({ response: { status: 500 } });
  fireEvent.click(screen.getByRole("button", { name: "Mark as deleted" }));
  expect(
    await screen.findByText(
      "Could not delete this entry. It remains unchanged.",
    ),
  ).toBeTruthy();
  expect(screen.getByRole("button", { name: "Mark as deleted" })).toBeTruthy();
  mocks.delete.mockResolvedValue({ response: { status: 204 } });
  fireEvent.click(screen.getByRole("button", { name: "Mark as deleted" }));
  expect(await screen.findByText(/Deleted:/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Mark as deleted" })).toBeNull();
  expect(mocks.delete).toHaveBeenCalled();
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
  fireEvent.click(screen.getByRole("tab", { name: /Backends/ }));
  expect(screen.getByText("api_key_env")).toBeTruthy();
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
  expect(await screen.findByText("Missing prerequisite.")).toBeTruthy();
  expect(screen.getAllByText("Backend: alpha").length).toBeGreaterThan(0);
  expect(screen.getAllByText("Backend: beta").length).toBeGreaterThan(0);
  expect(screen.getByText("a")).toBeTruthy();
  expect(screen.getByText("b")).toBeTruthy();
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
  renderSystem("backends");
  expect(await screen.findByText("enabled")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Edit enabled" }));
  expect(await screen.findByRole("checkbox", { name: "enabled" })).toBeTruthy();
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

  renderSystem("backends");
  expect(
    await screen.findByText("backend disabled by configuration"),
  ).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Edit enabled" }));
  const toggle = await screen.findByRole("checkbox", { name: "enabled" });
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
  fireEvent.click(await screen.findByRole("checkbox", { name: "enabled" }));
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
  renderSystem("backends");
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
    await screen.findByRole("checkbox", { name: "exec_enabled" }),
  ).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("checkbox"), { key: "Escape" });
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
  renderSystem("backends");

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
  fireEvent.click(screen.getByRole("tab", { name: /Backends/ }));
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

function mockOpenRouterSystem(
  capabilities: string[] = [
    "sessions",
    "backends",
    "system-configuration",
    "system-configuration-write",
    "openrouter-backend",
  ],
  configuration: components["schemas"]["SystemConfig"] = {
    managed_path: "aodev.toml",
    options: [],
  },
  etag = '"rev-1"',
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
        response: new Response(null, { headers: { ETag: etag } }),
      };
    return { data: undefined };
  });
}

it("shows the OpenRouter setup entry when the server supports it and no entry exists", async () => {
  mockOpenRouterSystem();
  renderSystem("backends");
  await screen.findByText("Set up OpenRouter");
  expect(
    screen.getByRole("button", { name: "Set up OpenRouter" }),
  ).toBeTruthy();
});

it("omits the OpenRouter setup entry on older servers without the capability", async () => {
  mockOpenRouterSystem(["sessions", "backends", "system-configuration"]);
  renderSystem("backends");
  expect(
    screen.queryByRole("button", { name: "Set up OpenRouter" }),
  ).toBeNull();
  expect(screen.queryByText("Set up OpenRouter")).toBeNull();
});

it("shows file-based instructions when managed configuration is read-only", async () => {
  mockOpenRouterSystem([
    "sessions",
    "backends",
    "system-configuration",
    "openrouter-backend",
  ]);
  renderSystem("backends");
  expect(
    await screen.findByText(/Managed configuration is read-only/),
  ).toBeTruthy();
  expect(await screen.findByText(/\[\[backends\]\]/)).toBeTruthy();
  expect(
    screen.queryByRole("button", { name: "Set up OpenRouter" }),
  ).toBeNull();
});

it("does not show the OpenRouter setup entry when an OpenRouter backend already exists", async () => {
  mockOpenRouterSystem(undefined, {
    managed_path: "aodev.toml",
    options: [
      {
        key: ["api_key_env"],
        backend_id: "openrouter",
        value: "OPENROUTER_API_KEY",
        source: "managed",
      },
    ],
  });
  renderSystem("backends");
  expect(
    screen.queryByRole("button", { name: "Set up OpenRouter" }),
  ).toBeNull();
});

it("stages an OpenRouter backend with an environment reference", async () => {
  let revision = 1;
  mockOpenRouterSystem();
  mocks.patch.mockImplementation(
    async (
      _path: string,
      request: {
        body: {
          backends: [{ id: string; kind: string; api_key_env?: string }];
        };
      },
    ) => {
      expect(request.body.backends[0]).toEqual({
        id: "openrouter",
        kind: "openrouter",
        api_key_env: "OPENROUTER_API_KEY",
      });
      revision += 1;
      return {
        data: { changes: [] },
        response: new Response(null, {
          headers: { ETag: `"rev-${revision}"` },
        }),
      };
    },
  );
  renderSystem("backends");
  fireEvent.click(
    await screen.findByRole("button", { name: "Set up OpenRouter" }),
  );
  await screen.findByRole("dialog", { name: "Set up OpenRouter" });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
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

it("stages an OpenRouter backend with a direct API key", async () => {
  mockOpenRouterSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem("backends");
  fireEvent.click(
    await screen.findByRole("button", { name: "Set up OpenRouter" }),
  );
  await screen.findByRole("dialog", { name: "Set up OpenRouter" });
  fireEvent.click(screen.getAllByRole("radio", { name: "Direct API key" })[0]);
  const keyInput = document.getElementById(
    "openrouter-api-key",
  ) as HTMLInputElement | null;
  if (!keyInput) throw new Error("expected #openrouter-api-key");
  fireEvent.change(keyInput, { target: { value: "sk-or-v1-test" } });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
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

it("reports a collision when the OpenRouter ID already exists", async () => {
  mockOpenRouterSystem();
  mocks.patch.mockImplementation(async () => ({
    error: { title: "Conflict" },
    response: new Response(null, { status: 409 }),
  }));
  renderSystem("backends");
  fireEvent.click(
    await screen.findByRole("button", { name: "Set up OpenRouter" }),
  );
  await screen.findByRole("dialog", { name: "Set up OpenRouter" });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await vi.waitFor(() =>
    expect(screen.getByRole("alert").textContent).toMatch(
      /A backend with this ID already exists/,
    ),
  );
  expect(mocks.patch).toHaveBeenCalledTimes(1);
});

it("reports a stale revision when the PATCH conflicts", async () => {
  mockOpenRouterSystem();
  mocks.patch.mockImplementation(async () => ({
    error: { title: "Conflict" },
    response: new Response(null, { status: 412 }),
  }));
  renderSystem("backends");
  fireEvent.click(
    await screen.findByRole("button", { name: "Set up OpenRouter" }),
  );
  await screen.findByRole("dialog", { name: "Set up OpenRouter" });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await vi.waitFor(() =>
    expect(screen.getByRole("alert").textContent).toMatch(
      /The configuration changed elsewhere/,
    ),
  );
  expect(mocks.patch).toHaveBeenCalledTimes(1);
});
