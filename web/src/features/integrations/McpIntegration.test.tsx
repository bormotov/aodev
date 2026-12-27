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
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { IntegrationsEditor } from "./Integrations";

type Integration = components["schemas"]["Integration"];
type McpIntegration = components["schemas"]["McpIntegration"];
type McpToolCatalog = components["schemas"]["McpToolCatalog"];

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    POST: mocks.post,
    PATCH: mocks.patch,
    DELETE: mocks.del,
  }),
}));

const connection = {
  baseUrl: "server",
  token: "token",
  implementation: "test",
  version: "1",
  capabilities: ["integrations", "skills", "mcp-integrations"],
  active_workspace_id: null as string | null,
};

const native: Integration = {
  id: "exa",
  name: "Exa",
  endpoint: "https://api.exa.ai",
  skill_id: null,
  skill_body: "Use Exa.",
  has_api_key: true,
  status: "ready",
};

const stdio: McpIntegration = {
  id: "mcp-stdio",
  name: "CAD server",
  idle_timeout_seconds: 30,
  call_timeout_seconds: 330,
  skill_id: "skill-cad",
  skill_body: "Use CAD carefully.",
  transport: {
    type: "stdio",
    command: "/usr/bin/cad",
    args: ["--stdio"],
    environment_names: ["CAD_TOKEN"],
  },
  revision: 2,
  status: "ready",
  diagnostic: null,
  discovered_at: "2026-01-15T10:00:00Z",
};

const bearer: McpIntegration = {
  id: "mcp-http",
  name: "Hosted API",
  idle_timeout_seconds: 900,
  call_timeout_seconds: 330,
  skill_id: null,
  skill_body: null,
  transport: {
    type: "streamable_http",
    url: "https://mcp.example.test/mcp",
    auth_mode: "bearer",
    header_name: null,
    has_secret: true,
    authorization_status: "not_required",
  },
  revision: 1,
  status: "ready",
  diagnostic: null,
  discovered_at: null,
};

const oauth: McpIntegration = {
  id: "mcp-oauth",
  name: "Authorized service",
  idle_timeout_seconds: 900,
  call_timeout_seconds: 330,
  skill_id: null,
  skill_body: null,
  transport: {
    type: "streamable_http",
    url: "https://auth.example.test/mcp",
    auth_mode: "oauth",
    header_name: null,
    has_secret: false,
    authorization_status: "unauthorized",
  },
  revision: 1,
  status: "authorization_required",
  diagnostic: null,
  discovered_at: null,
};

const tools: McpToolCatalog = {
  revision: 2,
  discovered_at: "2026-01-15T10:00:00Z",
  items: [
    {
      name: "create_solid",
      description: "Create a solid body",
      input_schema: {
        type: "object",
        properties: { size: { type: "number" } },
      },
    },
    {
      name: "list_planes",
      description: "List base planes",
      input_schema: { type: "object", properties: {} },
    },
    {
      name: "export_solid",
      description: "Export the final model",
      input_schema: {
        type: "object",
        properties: { format: { type: "string" } },
      },
    },
  ],
};

let nativeEntries: Integration[] = [];
let mcpEntries: McpIntegration[] = [];
let toolCatalogs: Record<string, McpToolCatalog> = {};

function defaultGet(
  path: string,
  options?: { params?: { path?: Record<string, string> } },
) {
  if (path === "/integrations") return Promise.resolve({ data: nativeEntries });
  if (path === "/mcp-integrations")
    return Promise.resolve({ data: mcpEntries });
  if (path === "/mcp-integrations/{integration_id}") {
    const id = options?.params?.path?.integration_id;
    return Promise.resolve({ data: mcpEntries.find((item) => item.id === id) });
  }
  if (path === "/mcp-integrations/{integration_id}/tools") {
    const id = options?.params?.path?.integration_id ?? "";
    return Promise.resolve({
      data: toolCatalogs[id] ?? {
        revision: null,
        discovered_at: null,
        items: [],
      },
    });
  }
  return Promise.resolve({ data: undefined });
}

function renderEditor(initialSelectedId?: string) {
  function Harness() {
    const [selectedId, setSelectedId] = useState<string | undefined>(
      initialSelectedId,
    );
    return (
      <IntegrationsEditor
        connection={connection}
        onUnauthorized={() => {}}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onClearSelection={() => setSelectedId(undefined)}
      />
    );
  }
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <QueryClientProvider client={client}>
      <Harness />
    </QueryClientProvider>,
  );
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

beforeEach(() => {
  vi.clearAllMocks();
  nativeEntries = [{ ...native }];
  mcpEntries = [{ ...stdio }, { ...bearer }, { ...oauth }];
  toolCatalogs = { [stdio.id]: tools, [bearer.id]: tools, [oauth.id]: tools };
  mocks.get.mockImplementation(defaultGet);
  vi.spyOn(window, "open").mockReturnValue(null);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("groups Native and MCP entries, filters both lists and keeps direct selection", async () => {
  renderEditor();
  expect(await screen.findByRole("region", { name: "Native" })).toBeTruthy();
  expect(screen.getByRole("region", { name: "MCP" })).toBeTruthy();
  const cad = await screen.findByRole("link", { name: /CAD server/ });
  expect(
    screen.getByText(
      "Select an integration from the list to see its settings.",
    ),
  ).toBeTruthy();
  expect(cad.getAttribute("href")).toBe("#/system/integrations/mcp-stdio");
  expect(cad.textContent).toContain("Ready");
  expect(cad.querySelector(".backend-list-id")).toBeNull();
  expect(cad.textContent).not.toContain("mcp-stdio");
  expect(
    screen.getByRole("link", { name: /Authorized service/ }).textContent,
  ).toContain("Authorization required");
  expect(screen.getByRole("link", { name: /Exa/ }).getAttribute("href")).toBe(
    "#/system/integrations/exa",
  );
  expect(screen.queryByLabelText("Endpoint")).toBeNull();

  const filter = screen.getByLabelText("Filter integrations");
  fireEvent.change(filter, { target: { value: "hosted" } });
  expect(screen.getByRole("link", { name: /Hosted API/ })).toBeTruthy();
  expect(screen.queryByRole("link", { name: /CAD server/ })).toBeNull();
  expect(screen.queryByRole("link", { name: /Exa/ })).toBeNull();
  expect(
    within(screen.getByRole("region", { name: "Native" })).getByText(
      "No integrations match the filter.",
    ),
  ).toBeTruthy();
  fireEvent.change(filter, { target: { value: "" } });

  const cadLink = screen.getByRole("link", { name: /CAD server/ });
  fireEvent.click(cadLink);
  expect(
    await screen.findByRole("heading", { name: "CAD server" }),
  ).toBeTruthy();
  expect(cadLink.getAttribute("aria-current")).toBe("true");
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "CAD server",
  );
  expect((screen.getByLabelText("Command") as HTMLInputElement).value).toBe(
    "/usr/bin/cad",
  );
  expect(
    (screen.getByLabelText("Arguments (one per line)") as HTMLTextAreaElement)
      .value,
  ).toBe("--stdio");
  expect(
    (screen.getByLabelText("Instructions (Markdown)") as HTMLTextAreaElement)
      .value,
  ).toBe("Use CAD carefully.");
  expect(screen.getByText("CAD_TOKEN")).toBeTruthy();

  fireEvent.change(filter, { target: { value: "nothing-matches" } });
  expect(screen.getAllByText("No integrations match the filter.")).toHaveLength(
    2,
  );
  expect(screen.getByRole("heading", { name: "CAD server" })).toBeTruthy();
  fireEvent.change(filter, { target: { value: "" } });

  fireEvent.click(screen.getByRole("link", { name: /Exa/ }));
  expect(await screen.findByRole("heading", { name: "Exa" })).toBeTruthy();
  expect((screen.getByLabelText("Endpoint") as HTMLInputElement).value).toBe(
    "https://api.exa.ai",
  );
});

it("isolates a failed catalog group and keeps native-only servers flat", async () => {
  mocks.get.mockImplementation((path: string, options?: never) => {
    if (path === "/integrations")
      return Promise.reject(new Error("native offline"));
    return defaultGet(path, options);
  });
  const first = renderEditor();
  const nativeRegion = await screen.findByRole("region", { name: "Native" });
  expect(
    (await within(nativeRegion).findByRole("alert")).textContent,
  ).toContain("Could not load integrations.");
  fireEvent.click(screen.getByRole("link", { name: /CAD server/ }));
  expect(
    await screen.findByRole("heading", { name: "CAD server" }),
  ).toBeTruthy();
  first.unmount();

  mocks.get.mockImplementation((path: string, options?: never) => {
    if (path === "/mcp-integrations")
      return Promise.reject(new Error("MCP offline"));
    return defaultGet(path, options);
  });
  const second = renderEditor("exa");
  expect(await screen.findByRole("heading", { name: "Exa" })).toBeTruthy();
  expect(
    (
      await within(screen.getByRole("region", { name: "MCP" })).findByRole(
        "alert",
      )
    ).textContent,
  ).toContain("Could not load MCP connections.");
  second.unmount();

  connection.capabilities = ["integrations", "skills"];
  mocks.get.mockImplementation(defaultGet);
  renderEditor();
  expect(await screen.findByRole("link", { name: /Exa/ })).toBeTruthy();
  expect(screen.queryByRole("region", { name: "MCP" })).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Add MCP connection" }),
  ).toBeNull();
  expect(
    screen.getByRole("list", { name: "Available integrations" }),
  ).toBeTruthy();
  connection.capabilities = ["integrations", "skills", "mcp-integrations"];
});

it("creates stdio and HTTP MCP connections with transport-specific fields", async () => {
  mocks.post.mockImplementation(
    async (path: string, options?: { body?: Record<string, unknown> }) => {
      if (path !== "/mcp-integrations") return { data: undefined };
      const body =
        options?.body as components["schemas"]["McpIntegrationCreate"];
      const created: McpIntegration = {
        id: `created-${mcpEntries.length}`,
        name: body.name,
        idle_timeout_seconds: body.idle_timeout_seconds ?? 900,
        call_timeout_seconds: body.call_timeout_seconds ?? 330,
        skill_id: body.skill_body ? "created-skill" : null,
        skill_body: body.skill_body ?? null,
        transport:
          body.transport.type === "stdio"
            ? {
                type: "stdio",
                command: body.transport.command,
                args: body.transport.args,
                environment_names: Object.keys(
                  body.transport.environment ?? {},
                ),
              }
            : {
                type: "streamable_http",
                url: body.transport.url,
                auth_mode: body.transport.auth_mode,
                header_name: body.transport.header_name ?? null,
                has_secret: body.transport.secret != null,
                authorization_status:
                  body.transport.auth_mode === "oauth"
                    ? "unauthorized"
                    : "not_required",
              },
        revision: 1,
        status: "untested",
        diagnostic: null,
        discovered_at: null,
      };
      mcpEntries = [...mcpEntries, created];
      return { data: created, response: { status: 201 } };
    },
  );
  renderEditor();
  await screen.findByRole("link", { name: /CAD server/ });
  fireEvent.click(screen.getByRole("button", { name: "Add MCP connection" }));
  expect(
    await screen.findByRole("heading", { name: "Create MCP connection" }),
  ).toBeTruthy();
  const timeout = screen.getByLabelText("Tool call timeout (seconds)");
  expect(timeout).toHaveProperty("value", "330");
  fireEvent.change(timeout, { target: { value: "120" } });
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: " Local CAD " },
  });
  fireEvent.change(screen.getByLabelText("Command"), {
    target: { value: "/opt/cad-mcp" },
  });
  fireEvent.change(screen.getByLabelText("Arguments (one per line)"), {
    target: { value: "--stdio\ntwo words" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Add environment variable" }),
  );
  expect(mocks.post).not.toHaveBeenCalled();
  const create = screen.getByRole("button", { name: "Create MCP connection" });
  const actions = create.closest(".final-actions") as HTMLElement;
  expect(
    within(actions)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Create MCP connection", "Cancel"]);
  fireEvent.change(screen.getByLabelText("Variable name"), {
    target: { value: "CAD_SECRET" },
  });
  fireEvent.change(screen.getByLabelText("Value"), {
    target: { value: "hidden-value" },
  });
  fireEvent.change(screen.getByLabelText("Idle timeout (seconds)"), {
    target: { value: "45" },
  });
  fireEvent.change(screen.getByLabelText("Instructions (Markdown)"), {
    target: { value: "New instructions" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Create MCP connection" }),
  );
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/mcp-integrations", {
      body: {
        name: "Local CAD",
        idle_timeout_seconds: 45,
        call_timeout_seconds: 120,
        transport: {
          type: "stdio",
          command: "/opt/cad-mcp",
          args: ["--stdio", "two words"],
          environment: { CAD_SECRET: "hidden-value" },
        },
        skill_body: "New instructions",
      },
    }),
  );
  expect(
    await screen.findByRole("heading", { name: "Local CAD" }),
  ).toBeTruthy();
  expect(screen.getByText("CAD_SECRET")).toBeTruthy();
  expect(
    (screen.getByLabelText("CAD_SECRET Value") as HTMLInputElement).value,
  ).toBe("");

  fireEvent.click(screen.getByRole("button", { name: "Add MCP connection" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Hosted OAuth" },
  });
  fireEvent.change(screen.getByLabelText("Transport"), {
    target: { value: "streamable_http" },
  });
  fireEvent.change(screen.getByLabelText("URL"), {
    target: { value: "https://mcp.example.test/oauth" },
  });
  fireEvent.change(screen.getByLabelText("Authorization"), {
    target: { value: "oauth" },
  });
  const httpTimeout = screen.getByLabelText("Tool call timeout (seconds)");
  expect(httpTimeout).toHaveProperty("value", "330");
  mocks.post.mockClear();
  fireEvent.click(
    screen.getByRole("button", { name: "Create MCP connection" }),
  );
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/mcp-integrations", {
      body: {
        name: "Hosted OAuth",
        idle_timeout_seconds: 900,
        call_timeout_seconds: 330,
        transport: {
          type: "streamable_http",
          url: "https://mcp.example.test/oauth",
          auth_mode: "oauth",
        },
      },
    }),
  );
});

it("edits stdio environment bindings as write-only and clears removed names", async () => {
  mocks.patch.mockImplementation(
    async (_path: string, options?: { body?: Record<string, unknown> }) => {
      const body =
        options?.body as components["schemas"]["McpIntegrationPatch"];
      const transport = body.transport;
      const updated: McpIntegration = {
        ...stdio,
        name: body.name ?? stdio.name,
        idle_timeout_seconds:
          body.idle_timeout_seconds ?? stdio.idle_timeout_seconds,
        call_timeout_seconds:
          body.call_timeout_seconds ?? stdio.call_timeout_seconds,
        transport:
          transport?.type === "stdio"
            ? {
                type: "stdio",
                command: transport.command,
                args: transport.args,
                environment_names: Object.entries(transport.environment ?? {})
                  .filter(([, value]) => value !== null)
                  .map(([key]) => key),
              }
            : stdio.transport,
        skill_body:
          "skill_body" in body ? (body.skill_body ?? null) : stdio.skill_body,
      };
      mcpEntries = mcpEntries.map((item) =>
        item.id === updated.id ? updated : item,
      );
      return { data: updated, response: { status: 200 } };
    },
  );
  renderEditor("mcp-stdio");
  await screen.findByRole("heading", { name: "CAD server" });
  const envInput = screen.getByLabelText("CAD_TOKEN Value") as HTMLInputElement;
  expect(envInput.type).toBe("password");
  expect(envInput.value).toBe("");
  expect(envInput.placeholder).toBe("Stored (leave blank to keep)");
  fireEvent.change(envInput, { target: { value: "updated-secret" } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}",
      expect.objectContaining({
        params: { path: { integration_id: "mcp-stdio" } },
        body: {
          name: "CAD server",
          idle_timeout_seconds: 30,
          call_timeout_seconds: 330,
          transport: {
            type: "stdio",
            command: "/usr/bin/cad",
            args: ["--stdio"],
            environment: { CAD_TOKEN: "updated-secret" },
          },
        },
      }),
    ),
  );
  await waitFor(() =>
    expect(
      (screen.getByLabelText("CAD_TOKEN Value") as HTMLInputElement).value,
    ).toBe(""),
  );
  const updatedSecret =
    mocks.patch.mock.calls[0][1].body.transport.environment.CAD_TOKEN;
  expect(updatedSecret).toBe("updated-secret");
  expect(JSON.stringify(mocks.patch.mock.calls[0][1].body)).not.toContain(
    "password",
  );

  fireEvent.click(screen.getByRole("button", { name: "Remove CAD_TOKEN" }));
  expect(
    screen.getByRole("button", { name: "Restore CAD_TOKEN" }),
  ).toBeTruthy();
  mocks.patch.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}",
      expect.objectContaining({
        body: expect.objectContaining({
          transport: {
            type: "stdio",
            command: "/usr/bin/cad",
            args: ["--stdio"],
            environment: { CAD_TOKEN: null },
          },
        }),
      }),
    ),
  );
  await waitFor(() => expect(screen.queryByText("CAD_TOKEN")).toBeNull());
});

it("edits HTTP secrets, header names and secret clearing", async () => {
  mocks.patch.mockImplementation(
    async (_path: string, options?: { body?: Record<string, unknown> }) => {
      const body =
        options?.body as components["schemas"]["McpIntegrationPatch"];
      const transport = body.transport;
      const updated: McpIntegration = {
        ...bearer,
        name: body.name ?? bearer.name,
        idle_timeout_seconds: body.idle_timeout_seconds ?? 900,
        call_timeout_seconds: body.call_timeout_seconds ?? 330,
        transport:
          transport?.type === "streamable_http"
            ? {
                type: "streamable_http",
                url: transport.url,
                auth_mode: transport.auth_mode,
                header_name:
                  transport.auth_mode === "api_key"
                    ? (transport.header_name ?? null)
                    : null,
                has_secret:
                  "secret" in transport
                    ? transport.secret !== null
                    : bearer.transport.type === "streamable_http" &&
                      bearer.transport.has_secret,
                authorization_status: "not_required",
              }
            : bearer.transport,
      };
      mcpEntries = mcpEntries.map((item) =>
        item.id === updated.id ? updated : item,
      );
      return { data: updated, response: { status: 200 } };
    },
  );
  renderEditor("mcp-http");
  await screen.findByRole("heading", { name: "Hosted API" });
  const secretInput = screen.getByLabelText("Secret") as HTMLInputElement;
  expect(secretInput.type).toBe("password");
  expect(secretInput.value).toBe("");
  expect(secretInput.placeholder).toBe("Secret is stored");
  fireEvent.change(secretInput, { target: { value: "replacement-secret" } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}",
      expect.objectContaining({
        body: expect.objectContaining({
          transport: {
            type: "streamable_http",
            url: "https://mcp.example.test/mcp",
            auth_mode: "bearer",
            secret: "replacement-secret",
          },
        }),
      }),
    ),
  );
  await waitFor(() =>
    expect((screen.getByLabelText("Secret") as HTMLInputElement).value).toBe(
      "",
    ),
  );

  mocks.patch.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Clear stored secret" }));
  expect(
    screen.getByText("The stored secret will be cleared when you save."),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}",
      expect.objectContaining({
        body: expect.objectContaining({
          transport: expect.objectContaining({ secret: null }),
        }),
      }),
    ),
  );
  await waitFor(() =>
    expect(
      (screen.getByLabelText("Secret") as HTMLInputElement).placeholder,
    ).toBe("Secret is required for this authorization mode"),
  );

  fireEvent.change(screen.getByLabelText("Authorization"), {
    target: { value: "api_key" },
  });
  expect((screen.getByLabelText("Header name") as HTMLInputElement).value).toBe(
    "X-API-Key",
  );
  fireEvent.change(screen.getByLabelText("Header name"), {
    target: { value: "X-Custom-Key" },
  });
  mocks.patch.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}",
      expect.objectContaining({
        body: expect.objectContaining({
          transport: expect.objectContaining({
            auth_mode: "api_key",
            header_name: "X-Custom-Key",
          }),
        }),
      }),
    ),
  );
});

it("validates drafts, retains unsaved edits on errors and recovers from conflicts", async () => {
  renderEditor("mcp-stdio");
  await screen.findByRole("heading", { name: "CAD server" });
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: " " } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Enter a connection name.",
  );
  expect(mocks.patch).not.toHaveBeenCalled();

  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Draft name" },
  });
  fireEvent.change(screen.getByLabelText("Idle timeout (seconds)"), {
    target: { value: "0" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toBe(
      "Enter a whole number of seconds from 1 to 86400.",
    ),
  );
  expect(mocks.patch).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Idle timeout (seconds)"), {
    target: { value: "30" },
  });
  const timeout = screen.getByLabelText("Tool call timeout (seconds)");
  fireEvent.change(timeout, { target: { value: "1.5" } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  expect(screen.getByRole("alert").textContent).toBe(
    "Enter a tool call timeout from 1 to 86400 whole seconds.",
  );
  expect(mocks.patch).not.toHaveBeenCalled();
  fireEvent.change(timeout, { target: { value: "330" } });
  fireEvent.change(screen.getByLabelText("Instructions (Markdown)"), {
    target: { value: "Changed instructions" },
  });

  mocks.patch.mockResolvedValueOnce({
    response: { status: 409 },
    error: {
      title: "MCP configuration changed",
      detail: "Reload before saving again.",
      code: "mcp_revision_conflict",
    },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  expect(await screen.findByText("MCP configuration changed")).toBeTruthy();
  expect(screen.getByText("Reload before saving again.")).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Draft name",
  );
  expect(
    (screen.getByLabelText("Instructions (Markdown)") as HTMLTextAreaElement)
      .value,
  ).toBe("Changed instructions");

  const updated: McpIntegration = {
    ...stdio,
    name: "Draft name",
    skill_body: "Changed instructions",
  };
  mcpEntries = mcpEntries.map((item) =>
    item.id === updated.id ? updated : item,
  );
  mocks.patch.mockResolvedValueOnce({
    data: updated,
    response: { status: 200 },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/mcp-integrations/{integration_id}",
      expect.objectContaining({
        body: expect.objectContaining({
          name: "Draft name",
          skill_body: "Changed instructions",
        }),
      }),
    ),
  );
  expect(await screen.findByText("MCP connection saved.")).toBeTruthy();
});

it("switches integrations without keeping unsaved MCP drafts", async () => {
  renderEditor("mcp-stdio");
  await screen.findByRole("heading", { name: "CAD server" });
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Unsaved draft" },
  });
  fireEvent.change(screen.getByLabelText("Instructions (Markdown)"), {
    target: { value: "Draft instructions" },
  });
  fireEvent.click(screen.getByRole("link", { name: /Hosted API/ }));
  expect(
    await screen.findByRole("heading", { name: "Hosted API" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Hosted API",
  );
  expect((screen.getByLabelText("URL") as HTMLInputElement).value).toBe(
    "https://mcp.example.test/mcp",
  );
  expect((screen.getByLabelText("Secret") as HTMLInputElement).value).toBe("");
  fireEvent.click(screen.getByRole("link", { name: /CAD server/ }));
  expect(
    await screen.findByRole("heading", { name: "CAD server" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "CAD server",
  );
  expect(
    (screen.getByLabelText("Instructions (Markdown)") as HTMLTextAreaElement)
      .value,
  ).toBe("Use CAD carefully.");
});

it("deletes a connection with confirmation and keeps it on conflict", async () => {
  renderEditor("mcp-stdio");
  await screen.findByRole("heading", { name: "CAD server" });
  mocks.del.mockResolvedValueOnce({
    response: { status: 409, ok: false },
    error: {
      title: "MCP connection is referenced",
      detail: "Remove agent references first.",
      code: "mcp_integration_in_use",
    },
  });
  fireEvent.click(screen.getByRole("button", { name: "Delete connection" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(mocks.del).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Delete connection" }));
  const conflictDialog = await screen.findByRole("dialog");
  fireEvent.click(
    within(conflictDialog).getByRole("button", { name: "Delete connection" }),
  );
  await waitFor(() =>
    expect(mocks.del).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}",
      { params: { path: { integration_id: "mcp-stdio" } } },
    ),
  );
  expect(await within(conflictDialog).findByRole("alert")).toBeTruthy();
  expect(within(conflictDialog).getByRole("alert").textContent).toContain(
    "Remove agent references first.",
  );
  fireEvent.click(
    within(conflictDialog).getByRole("button", { name: "Cancel" }),
  );
  expect(
    await screen.findByRole("heading", { name: "CAD server" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Delete connection" }));
  const retryDialog = await screen.findByRole("dialog");

  mcpEntries = mcpEntries.filter((item) => item.id !== "mcp-stdio");
  mocks.del.mockClear();
  mocks.del.mockResolvedValue({ response: { status: 204, ok: true } });
  fireEvent.click(
    within(retryDialog).getByRole("button", { name: "Delete connection" }),
  );
  await waitFor(() =>
    expect(
      screen.getByText(
        "Select an integration from the list to see its settings.",
      ),
    ).toBeTruthy(),
  );
  expect(screen.queryByRole("heading", { name: "CAD server" })).toBeNull();
});

it("shows searchable tool schemas with no per-tool switches and refresh diagnostics", async () => {
  renderEditor("mcp-stdio");
  await screen.findByRole("heading", { name: "CAD server" });
  expect(await screen.findByText("export_solid")).toBeTruthy();
  expect(screen.getByText("Export the final model")).toBeTruthy();
  const schema = screen
    .getByText("export_solid")
    .closest("li")
    ?.querySelector("pre");
  expect(schema?.textContent).toContain('"format": {');
  expect(schema?.textContent).toContain('"type": "string"');
  const toolsList = screen.getByRole("list", { name: "Tools" });
  expect(within(toolsList).queryByRole("checkbox")).toBeNull();
  expect(within(toolsList).queryByRole("switch")).toBeNull();

  const filter = screen.getByLabelText("Filter tools");
  fireEvent.change(filter, { target: { value: "format" } });
  expect(screen.getByText("export_solid")).toBeTruthy();
  expect(screen.queryByText("create_solid")).toBeNull();
  fireEvent.change(filter, { target: { value: "missing" } });
  expect(screen.getByText("No tools match the filter.")).toBeTruthy();
  fireEvent.change(filter, { target: { value: "" } });
  expect(screen.getByText("create_solid")).toBeTruthy();

  const tested: McpIntegration = {
    ...stdio,
    status: "ready",
    diagnostic: "Probe discovered every page.",
  };
  mcpEntries = mcpEntries.map((item) =>
    item.id === tested.id ? tested : item,
  );
  mocks.post.mockResolvedValueOnce({
    data: tested,
    response: { status: 200 },
  });
  fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}/test",
      { params: { path: { integration_id: "mcp-stdio" } } },
    ),
  );
  expect(await screen.findByText("Probe discovered every page.")).toBeTruthy();
  expect(screen.getByText("Connection tested.")).toBeTruthy();

  toolCatalogs = {
    ...toolCatalogs,
    [stdio.id]: {
      revision: 3,
      discovered_at: "2026-01-15T10:05:00Z",
      items: [
        {
          name: "final_page_tool",
          description: "The final tool from the refreshed snapshot",
          input_schema: { type: "object", properties: {} },
        },
      ],
    },
  };
  const refreshed: McpIntegration = {
    ...stdio,
    revision: 3,
    status: "unavailable",
    diagnostic: "MCP connection or discovery failed.",
  };
  mcpEntries = mcpEntries.map((item) =>
    item.id === refreshed.id ? refreshed : item,
  );
  mocks.post.mockResolvedValueOnce({
    data: refreshed,
    response: { status: 200 },
  });
  fireEvent.click(screen.getByRole("button", { name: "Refresh catalog" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}/refresh",
      { params: { path: { integration_id: "mcp-stdio" } } },
    ),
  );
  expect(
    await screen.findByText("MCP connection or discovery failed."),
  ).toBeTruthy();
  expect(screen.getAllByText("Unavailable").length).toBeGreaterThan(0);
  expect(await screen.findByText("final_page_tool")).toBeTruthy();
  expect(screen.getByText("Catalog refreshed.")).toBeTruthy();
});

it("keeps the previous selection and draft when a stale tools response arrives", async () => {
  const stale = deferred<{ data: McpToolCatalog }>();
  mocks.get.mockImplementation(
    (
      path: string,
      options?: { params?: { path?: Record<string, string> } },
    ) => {
      if (
        path === "/mcp-integrations/{integration_id}/tools" &&
        options?.params?.path?.integration_id === "mcp-stdio"
      )
        return stale.promise;
      return defaultGet(path, options);
    },
  );
  renderEditor("mcp-stdio");
  await screen.findByRole("heading", { name: "CAD server" });
  expect(screen.getByText("Loading tools…")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: /Hosted API/ }));
  expect(
    await screen.findByRole("heading", { name: "Hosted API" }),
  ).toBeTruthy();
  expect(await screen.findByText("create_solid")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Draft on second" },
  });
  stale.resolve({
    data: {
      revision: 1,
      discovered_at: null,
      items: [
        {
          name: "stale_tool",
          description: "Old selection tool",
          input_schema: { type: "object" },
        },
      ],
    },
  });
  await waitFor(() => expect(screen.getByText("create_solid")).toBeTruthy());
  expect(screen.queryByText("stale_tool")).toBeNull();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Draft on second",
  );
});

it("supports OAuth consent, denial, retry, expiry and disconnect controls", async () => {
  renderEditor("mcp-oauth");
  await screen.findByRole("heading", { name: "Authorized service" });
  expect(screen.getByText("Not authorized")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Authorize" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Disconnect" })).toBeNull();

  const start = {
    authorization_url: "https://auth.example.test/authorize?state=abc",
    expires_at: new Date(Date.now() + 60_000).toISOString(),
  };
  mocks.post.mockResolvedValueOnce({ data: start, response: { status: 200 } });
  fireEvent.click(screen.getByRole("button", { name: "Authorize" }));
  expect(
    await screen.findByText(/Complete authorization in the browser tab/),
  ).toBeTruthy();
  const link = screen.getByRole("link", { name: "Open authorization page" });
  expect(link.getAttribute("href")).toBe(start.authorization_url);
  await waitFor(() =>
    expect(window.open).toHaveBeenCalledWith(
      start.authorization_url,
      "_blank",
      "noopener",
    ),
  );

  mocks.get.mockResolvedValueOnce({
    data: { ...oauth },
    response: { status: 200 },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Check authorization status" }),
  );
  expect(
    await screen.findByText("Authorization was not completed. Try again."),
  ).toBeTruthy();
  expect(
    screen.queryByText(/Complete authorization in the browser tab/),
  ).toBeNull();

  mocks.post.mockResolvedValueOnce({ data: start, response: { status: 200 } });
  fireEvent.click(screen.getByRole("button", { name: "Authorize" }));
  await screen.findByText(/Complete authorization in the browser tab/);

  const authorized: McpIntegration = {
    ...oauth,
    transport: {
      ...(oauth.transport as Extract<
        McpIntegration["transport"],
        { type: "streamable_http" }
      >),
      authorization_status: "authorized",
    },
    status: "ready",
  };
  mcpEntries = mcpEntries.map((item) =>
    item.id === authorized.id ? authorized : item,
  );
  mocks.get.mockResolvedValueOnce({
    data: authorized,
    response: { status: 200 },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Check authorization status" }),
  );
  expect(await screen.findByText("Authorized")).toBeTruthy();
  expect(screen.getByText("Authorization complete.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Disconnect" })).toBeTruthy();

  const disconnected: McpIntegration = {
    ...oauth,
    transport: {
      ...(oauth.transport as Extract<
        McpIntegration["transport"],
        { type: "streamable_http" }
      >),
      authorization_status: "unauthorized",
    },
  };
  mcpEntries = mcpEntries.map((item) =>
    item.id === disconnected.id ? disconnected : item,
  );
  mocks.del.mockResolvedValueOnce({
    data: disconnected,
    response: { status: 200 },
  });
  fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
  await waitFor(() =>
    expect(mocks.del).toHaveBeenCalledWith(
      "/mcp-integrations/{integration_id}/authorization",
      { params: { path: { integration_id: "mcp-oauth" } } },
    ),
  );
  expect(await screen.findByText("Not authorized")).toBeTruthy();
  expect(screen.getByText("Authorization disconnected.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Disconnect" })).toBeNull();
});

it("shows expired grants and retries a failed authorization start", async () => {
  const expired: McpIntegration = {
    ...oauth,
    transport: {
      ...(oauth.transport as Extract<
        McpIntegration["transport"],
        { type: "streamable_http" }
      >),
      authorization_status: "expired",
    },
    status: "authorization_required",
  };
  mcpEntries = [expired];
  mocks.post.mockResolvedValueOnce({
    response: { status: 503 },
    error: {
      title: "Credential storage unavailable",
      detail: "Credential storage is unavailable.",
      code: "integration_credential_unavailable",
    },
  });
  renderEditor("mcp-oauth");
  await screen.findByRole("heading", { name: "Authorized service" });
  expect(screen.getByText("Authorization expired")).toBeTruthy();
  const retry = screen.getByRole("button", { name: "Authorize again" });
  fireEvent.click(retry);
  expect(
    await screen.findByText("Credential storage unavailable"),
  ).toBeTruthy();
  expect(screen.getByRole("button", { name: "Authorize again" })).toBeTruthy();
});
