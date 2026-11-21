// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { System } from "./System";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    POST: mocks.post,
    PATCH: mocks.patch,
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
  mocks.patch.mockClear();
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
    { key: ["server", "host"], value: "127.0.0.1", source: "default" },
    { key: ["server", "exec_unknown"], value: "x", source: "default" },
    {
      key: ["server", "cors_origins"],
      value: ["https://example.test"],
      source: "default",
    },
    { key: ["workspace", "exec_enabled"], value: false, source: "default" },
  ],
};

function mockConfigSystem(
  capabilities = [
    "sessions",
    "system-configuration",
    "system-configuration-write",
  ],
) {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: { implementation: "aodev", version: "1.0", capabilities },
      };
    if (path === "/backends") return { data: { backends: [] } };
    if (path === "/system/config")
      return {
        data: configData,
        response: new Response(null, { headers: { ETag: '"rev-1"' } }),
      };
    return { data: undefined };
  });
}

it("loads effective configuration only when its capability is advertised", async () => {
  mockConfigSystem(["sessions"]);
  renderSystem();
  await screen.findByText("aodev");
  expect(mocks.get).not.toHaveBeenCalledWith("/system/config");
});

it("renders source details, backend identity and the pending restart count", async () => {
  mockConfigSystem();
  renderSystem();
  await screen.findByText("Effective configuration");
  expect((await screen.findAllByText("File")).length).toBeGreaterThan(0);
  expect(screen.getByText("team.toml")).toBeTruthy();
  expect(screen.getByText("Backend: local")).toBeTruthy();
  expect(
    screen.getByText("4 configuration options are staged for restart."),
  ).toBeTruthy();
  expect(screen.getByText("runtime.toml")).toBeTruthy();
  expect(
    screen.getAllByText("Overridden by File (runtime.toml).").length,
  ).toBeGreaterThan(0);
  expect(screen.getByText("Masked value changed")).toBeTruthy();
  expect(screen.getByText("Removal staged")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Edit server.host" })).toBeTruthy();
  expect(
    screen.queryByRole("button", { name: "Edit server.exec_unknown" }),
  ).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Edit server.cors_origins" }),
  ).toBeNull();
});

it("infers a scalar editor from a default and opens a labelled accessible dialog", async () => {
  mockConfigSystem();
  renderSystem();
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

it("uses a switch for boolean options and leaves blank masked values unchanged", async () => {
  mockConfigSystem();
  renderSystem();
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit workspace.exec_enabled" }),
  );
  expect(
    await screen.findByRole("checkbox", { name: "exec_enabled" }),
  ).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("checkbox"), { key: "Escape" });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  fireEvent.click(screen.getByRole("button", { name: "Edit logging.file" }));
  const secret = await screen.findByLabelText("file");
  expect((secret as HTMLInputElement).type).toBe("password");
  expect((secret as HTMLInputElement).value).toBe("");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(mocks.patch).not.toHaveBeenCalled();
});

it("submits one typed option with the exact revision and reset as null", async () => {
  mockConfigSystem();
  mocks.patch.mockResolvedValue({
    data: { changes: [] },
    response: new Response(null, { headers: { ETag: '"rev-2"' } }),
  });
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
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
  renderSystem();
  expect(await screen.findByText("sqlite")).toBeTruthy();
  expect(
    await screen.findByText("Could not load effective configuration."),
  ).toBeTruthy();
});

it("reloads effective configuration from the System refresh action", async () => {
  mockConfigSystem();
  renderSystem();
  await screen.findByText("Effective configuration");
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() =>
    expect(
      mocks.get.mock.calls.filter(([path]) => path === "/system/config"),
    ).toHaveLength(2),
  );
});
