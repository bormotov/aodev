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
import { Integrations, IntegrationsEditor } from "./Integrations";

type Integration = components["schemas"]["Integration"];

const mocks = vi.hoisted(() => ({ get: vi.fn(), patch: vi.fn() }));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({ GET: mocks.get, PATCH: mocks.patch }),
}));

const connection = {
  baseUrl: "server",
  token: "token",
  implementation: "test",
  version: "1",
  capabilities: ["integrations", "skills"],
  active_workspace_id: null,
};
const entry: Integration = {
  id: "exa",
  name: "Exa",
  endpoint: "https://api.exa.ai",
  skill_id: null,
  skill_body: null,
  has_api_key: true,
  status: "ready",
};
const tavily: Integration = {
  id: "tavily",
  name: "Tavily",
  endpoint: "https://api.tavily.com",
  skill_id: null,
  skill_body: null,
  has_api_key: false,
  status: "needs_api_key",
};

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  render(
    <QueryClientProvider client={client}>
      <Integrations connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
}

function renderEditor(selectedId?: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  function Harness() {
    const [selection, setSelection] = useState(selectedId);
    return (
      <IntegrationsEditor
        connection={connection}
        onUnauthorized={() => {}}
        selectedId={selection}
        onSelect={setSelection}
      />
    );
  }
  return render(
    <QueryClientProvider client={client}>
      <Harness />
    </QueryClientProvider>,
  );
}

function formFor(name: string) {
  const section = screen
    .getByRole("heading", { name })
    .closest("section") as HTMLElement;
  return within(section);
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
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/integrations" ? [entry] : { items: [], next_cursor: null },
    }),
  );
  mocks.patch.mockResolvedValue({ data: entry, response: { status: 200 } });
});
afterEach(cleanup);

it("prompts for a selection and lists integrations with text status", async () => {
  mocks.get.mockImplementation(async (path: string) => ({
    data: path === "/integrations" ? [entry, tavily] : undefined,
  }));
  renderPage();
  await screen.findByRole("link", { name: /Exa/ });
  expect(
    screen.getByText(
      "Select an integration from the list to see its settings.",
    ),
  ).toBeTruthy();
  expect(screen.queryByLabelText("Endpoint")).toBeNull();

  const exa = screen.getByRole("link", { name: /Exa/ });
  expect(exa.getAttribute("href")).toBe("#/system/integrations/exa");
  expect(exa.textContent).toContain("Ready");
  expect(exa.querySelector(".backend-list-id")).toBeNull();
  expect(exa.querySelector(".status-dot-ok")).toBeTruthy();
  expect(exa.querySelector(".backend-list-main")?.firstElementChild).toBe(
    exa.querySelector(".status-dot-ok"),
  );
  const tavilyLink = screen.getByRole("link", { name: /Tavily/ });
  expect(tavilyLink.textContent).toContain("API key is required");
  expect(tavilyLink.getAttribute("aria-current")).toBeNull();
});

it("shows saved agents for the selected integration and clears stale rows", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.get.mockImplementation(async (path: string) => ({
    data:
      path === "/integrations"
        ? [entry, tavily]
        : {
            items: [
              {
                id: "agent-exa",
                name: "Exa agent",
                integration_ids: ["exa"],
              },
              {
                id: "agent-tavily",
                name: "Tavily agent",
                integration_ids: ["tavily"],
              },
            ],
            next_cursor: null,
          },
  }));
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  function Harness() {
    const [selection, setSelection] = useState("exa");
    return (
      <IntegrationsEditor
        connection={connection}
        onUnauthorized={() => {}}
        selectedId={selection}
        onSelect={setSelection}
      />
    );
  }
  render(
    <QueryClientProvider client={client}>
      <Harness />
    </QueryClientProvider>,
  );
  expect(
    await screen.findByRole("heading", {
      name: "Agents selecting this integration (1)",
    }),
  ).toBeTruthy();
  expect(screen.getByText("Exa agent")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: /Tavily/ }));
  expect(await screen.findByText("Tavily agent")).toBeTruthy();
  expect(screen.queryByText("Exa agent")).toBeNull();
  connection.capabilities = ["integrations", "skills"];
});

it("selects, marks the active row, filters and switches without keeping a draft", async () => {
  mocks.get.mockImplementation(async (path: string) => ({
    data: path === "/integrations" ? [entry, tavily] : undefined,
  }));
  renderEditor();

  const exa = await screen.findByRole("link", { name: /Exa/ });
  fireEvent.click(exa);
  expect(await screen.findByRole("heading", { name: "Exa" })).toBeTruthy();
  expect(exa.getAttribute("aria-current")).toBe("true");
  expect((screen.getByLabelText("Endpoint") as HTMLInputElement).value).toBe(
    "https://api.exa.ai",
  );
  fireEvent.change(screen.getByLabelText("Endpoint"), {
    target: { value: "https://draft.example" },
  });
  fireEvent.change(screen.getByLabelText("API key"), {
    target: { value: "draft-secret" },
  });

  fireEvent.change(screen.getByLabelText("Filter integrations"), {
    target: { value: "tav" },
  });
  expect(screen.getByRole("link", { name: /Tavily/ })).toBeTruthy();
  expect(screen.queryByRole("link", { name: /Exa/ })).toBeNull();
  // Filtering hides the selected row but keeps its form open.
  expect(screen.getByRole("heading", { name: "Exa" })).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Filter integrations"), {
    target: { value: "nothing" },
  });
  expect(screen.getByText("No integrations match the filter.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Filter integrations"), {
    target: { value: "" },
  });
  expect(screen.getAllByRole("link")).toHaveLength(2);

  fireEvent.click(screen.getByRole("link", { name: /Tavily/ }));
  expect(await screen.findByRole("heading", { name: "Tavily" })).toBeTruthy();
  expect((screen.getByLabelText("Endpoint") as HTMLInputElement).value).toBe(
    "https://api.tavily.com",
  );
  expect((screen.getByLabelText("API key") as HTMLInputElement).value).toBe("");
  expect(screen.queryByText("https://draft.example")).toBeNull();

  fireEvent.click(screen.getByRole("link", { name: /Exa/ }));
  expect(await screen.findByRole("heading", { name: "Exa" })).toBeTruthy();
  expect((screen.getByLabelText("Endpoint") as HTMLInputElement).value).toBe(
    "https://api.exa.ai",
  );
  expect((screen.getByLabelText("API key") as HTMLInputElement).value).toBe("");
});

it("reports loading, an empty catalog and a failed request with retry", async () => {
  mocks.get.mockImplementation(() => new Promise(() => {}));
  renderEditor();
  expect((await screen.findAllByText("Loading integrations…")).length).toBe(2);
  cleanup();

  mocks.get.mockImplementation(async () => ({ data: [] }));
  renderEditor();
  expect(
    (await screen.findAllByText("No integrations are available.")).length,
  ).toBe(2);
  cleanup();

  mocks.get.mockRejectedValueOnce(new Error("offline"));
  mocks.get.mockImplementation(async () => ({ data: [entry] }));
  renderEditor();
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByText("Could not load integrations.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("link", { name: /Exa/ })).toBeTruthy();
});

it("reports a missing integration id and keeps the list available", async () => {
  mocks.get.mockImplementation(async (path: string) => ({
    data: path === "/integrations" ? [entry, tavily] : undefined,
  }));
  renderEditor("ghost");
  expect(
    await screen.findByRole("heading", { name: "Integration not found" }),
  ).toBeTruthy();
  expect(screen.getByText(/not in the catalog/)).toBeTruthy();
  expect(screen.getByRole("link", { name: /Exa/ })).toBeTruthy();
  expect(screen.queryByLabelText("Endpoint")).toBeNull();
});

it("saves endpoint and inline Skill settings without filling the saved key", async () => {
  renderEditor("exa");
  await screen.findByRole("heading", { name: "Exa" });
  expect((screen.getByLabelText("API key") as HTMLInputElement).value).toBe("");
  fireEvent.change(screen.getByLabelText("Endpoint"), {
    target: { value: "https://search.example" },
  });
  fireEvent.change(screen.getByLabelText("Instructions (Markdown)"), {
    target: { value: "Use search and cite sources." },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        params: { path: { integration_id: "exa" } },
        body: {
          endpoint: "https://search.example",
          skill_body: "Use search and cite sources.",
        },
      }),
    ),
  );
});

it("sets, replaces, and clears a key as explicit write-only operations", async () => {
  let catalogue: Integration[] = [{ ...tavily }];
  mocks.get.mockImplementation(async (path: string) => ({
    data: path === "/integrations" ? catalogue : undefined,
  }));
  mocks.patch.mockImplementation(async (_path, request: { body: unknown }) => {
    const body = request.body as components["schemas"]["IntegrationPatch"];
    const current = catalogue[0];
    const updated: Integration = {
      ...current,
      has_api_key:
        "api_key" in body ? body.api_key !== null : current.has_api_key,
      status:
        "api_key" in body
          ? body.api_key !== null
            ? "ready"
            : "needs_api_key"
          : current.status,
    };
    catalogue = [updated];
    return { data: updated, response: { status: 200 } };
  });
  renderPage();
  fireEvent.click(await screen.findByRole("link", { name: /Tavily/ }));
  await screen.findByRole("heading", { name: "Tavily" });
  let input = screen.getByLabelText("API key");
  expect((input as HTMLInputElement).value).toBe("");
  fireEvent.change(input, { target: { value: "first-secret" } });
  fireEvent.click(
    screen.getByRole("button", { name: "Save settings and key" }),
  );
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        params: { path: { integration_id: "tavily" } },
        body: expect.objectContaining({ api_key: "first-secret" }),
      }),
    ),
  );
  await waitFor(() => expect((input as HTMLInputElement).value).toBe(""));
  expect(await screen.findByText("Integration settings saved.")).toBeTruthy();
  expect((await screen.findAllByText("Ready")).length).toBeGreaterThan(0);

  input = screen.getByLabelText("API key");
  fireEvent.change(input, { target: { value: "replacement-secret" } });
  fireEvent.click(
    screen.getByRole("button", { name: "Save settings and key" }),
  );
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        body: expect.objectContaining({ api_key: "replacement-secret" }),
      }),
    ),
  );

  const writes = mocks.patch.mock.calls.length;
  fireEvent.click(await screen.findByRole("button", { name: "Clear key" }));
  const dialog = await screen.findByRole("dialog", { name: "Clear key" });
  expect(mocks.patch).toHaveBeenCalledTimes(writes);
  fireEvent.click(within(dialog).getByRole("button", { name: "Clear key" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        body: { endpoint: "https://api.tavily.com", api_key: null },
      }),
    ),
  );
  expect(
    (await screen.findAllByText("API key is required")).length,
  ).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "Clear key" })).toBeNull();
});

it("edits and clears Markdown instructions against the saved baseline", async () => {
  let catalogue: Integration[] = [
    { ...entry, skill_body: "Use Exa and cite sources." },
  ];
  mocks.get.mockImplementation(async (path: string) => ({
    data: path === "/integrations" ? catalogue : undefined,
  }));
  mocks.patch.mockImplementation(async (_path, request: { body: unknown }) => {
    const body = request.body as components["schemas"]["IntegrationPatch"];
    const current = catalogue[0];
    const updated: Integration = {
      ...current,
      endpoint: body.endpoint ?? current.endpoint,
      skill_body:
        "skill_body" in body ? (body.skill_body ?? null) : current.skill_body,
    };
    catalogue = [updated];
    return { data: updated, response: { status: 200 } };
  });
  renderEditor("exa");
  const textarea = await screen.findByLabelText("Instructions (Markdown)");
  expect((textarea as HTMLTextAreaElement).value).toBe(
    "Use Exa and cite sources.",
  );
  fireEvent.change(textarea, { target: { value: "Updated guidance." } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        body: {
          endpoint: "https://api.exa.ai",
          skill_body: "Updated guidance.",
        },
      }),
    ),
  );
  await waitFor(() =>
    expect(
      (screen.getByLabelText("Instructions (Markdown)") as HTMLTextAreaElement)
        .value,
    ).toBe("Updated guidance."),
  );

  fireEvent.change(screen.getByLabelText("Instructions (Markdown)"), {
    target: { value: "" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        body: { endpoint: "https://api.exa.ai", skill_body: null },
      }),
    ),
  );
});

it("shows safe validation details when a save fails", async () => {
  mocks.patch.mockResolvedValue({
    response: { status: 400 },
    error: {
      title: "Invalid integration settings",
      detail: "The endpoint is invalid.",
      code: "validation_error",
    },
  });
  renderEditor("exa");
  await screen.findByRole("heading", { name: "Exa" });
  fireEvent.change(screen.getByLabelText("API key"), {
    target: { value: "must-not-leak" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Save settings and key" }),
  );
  expect((await screen.findByRole("alert")).textContent).toContain(
    "The endpoint is invalid.",
  );
  expect(screen.getByRole("alert").textContent).not.toContain("must-not-leak");
});

it("isolates a late save result when the selection changes", async () => {
  let catalogue: Integration[] = [{ ...entry }, { ...tavily }];
  mocks.get.mockImplementation(async (path: string) => ({
    data: path === "/integrations" ? catalogue : undefined,
  }));
  const pending = deferred<{
    data: Integration;
    response: { status: number };
  }>();
  mocks.patch.mockReturnValueOnce(pending.promise);
  renderEditor();

  fireEvent.click(await screen.findByRole("link", { name: /Exa/ }));
  await screen.findByRole("heading", { name: "Exa" });
  fireEvent.change(screen.getByLabelText("API key"), {
    target: { value: "late-secret" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Save settings and key" }),
  );

  fireEvent.click(screen.getByRole("link", { name: /Tavily/ }));
  expect(await screen.findByRole("heading", { name: "Tavily" })).toBeTruthy();
  const tavilyForm = formFor("Tavily");
  expect(
    (tavilyForm.getByLabelText("Endpoint") as HTMLInputElement).value,
  ).toBe("https://api.tavily.com");
  expect((tavilyForm.getByLabelText("API key") as HTMLInputElement).value).toBe(
    "",
  );

  const updated = { ...entry, has_api_key: true, status: "ready" as const };
  catalogue = [updated, { ...tavily }];
  pending.resolve({ data: updated, response: { status: 200 } });

  await waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  // The submitted integration's row updates while Tavily stays selected and
  // the open form keeps its own values and feedback.
  expect(await screen.findByRole("link", { name: /Exa/ })).toBeTruthy();
  expect(
    screen.getByRole("link", { name: /Tavily/ }).getAttribute("aria-current"),
  ).toBe("true");
  expect(tavilyForm.queryByText("Integration settings saved.")).toBeNull();
  expect(
    (tavilyForm.getByLabelText("Endpoint") as HTMLInputElement).value,
  ).toBe("https://api.tavily.com");
});

it("orders native and MCP connections inside their existing groups", async () => {
  const available = {
    ...connection,
    capabilities: ["integrations", "mcp-integrations"],
  };
  const names = ["Tool 10", "apple", "Tool 2"];
  mocks.get.mockImplementation(async (path: string) => ({
    data:
      path === "/integrations"
        ? names.map((name, index) => ({
            ...entry,
            id: `native-${index}`,
            name,
          }))
        : path === "/mcp-integrations"
          ? names.map((name, index) => ({
              id: `mcp-${index}`,
              name,
              status: "ready",
            }))
          : { items: [], next_cursor: null },
  }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <IntegrationsEditor
        connection={available}
        onUnauthorized={() => {}}
        onSelect={() => {}}
        selectedId={undefined}
      />
    </QueryClientProvider>,
  );
  for (const group of ["Native", "MCP"]) {
    const list = await screen.findByRole("list", { name: group });
    expect(
      [...list.querySelectorAll(".backend-list-name")].map(
        (item) => item.textContent,
      ),
    ).toEqual(["apple", "Tool 2", "Tool 10"]);
  }
});
