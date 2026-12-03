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
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Integrations } from "./Integrations";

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
const entry = {
  id: "exa",
  name: "Exa",
  endpoint: "https://api.exa.ai",
  skill_id: null,
  skill_body: null,
  has_api_key: true,
  status: "ready" as const,
};
const tavily = {
  id: "tavily",
  name: "Tavily",
  endpoint: "https://api.tavily.com",
  skill_id: null,
  skill_body: null,
  has_api_key: false,
  status: "needs_api_key" as const,
};
const skill = {
  id: "research",
  name: "Research",
  description: "Guide",
  body: "",
  project_label: null,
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

function formFor(name: string) {
  const section = screen
    .getByRole("heading", { name })
    .closest("section") as HTMLElement;
  return within(section);
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/integrations"
          ? [entry]
          : { items: [skill], next_cursor: null },
    }),
  );
  mocks.patch.mockResolvedValue({ data: entry, response: { status: 200 } });
});
afterEach(cleanup);

it("saves endpoint and inline Skill settings without filling the saved key", async () => {
  renderPage();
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
  renderPage();
  await screen.findByRole("heading", { name: "Exa" });
  let input = screen.getByLabelText("API key");
  fireEvent.change(input, { target: { value: "first-secret" } });
  fireEvent.click(
    screen.getByRole("button", { name: "Save settings and key" }),
  );
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        body: expect.objectContaining({ api_key: "first-secret" }),
      }),
    ),
  );
  await waitFor(() => expect((input as HTMLInputElement).value).toBe(""));
  expect(screen.getByText("Integration settings saved.")).toBeTruthy();
  cleanup();
  renderPage();
  await screen.findByRole("heading", { name: "Exa" });
  input = screen.getByLabelText("API key");
  expect((input as HTMLInputElement).value).toBe("");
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
  fireEvent.click(screen.getByRole("button", { name: "Clear key" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        body: { endpoint: "https://api.exa.ai", api_key: null },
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
  renderPage();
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

it("renders Tavily beside Exa and saves its key and Skill without returning the key", async () => {
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/integrations"
          ? [entry, tavily]
          : { items: [skill], next_cursor: null },
    }),
  );
  mocks.patch.mockResolvedValue({ data: tavily, response: { status: 200 } });

  renderPage();
  await screen.findByRole("heading", { name: "Exa" });
  await screen.findByRole("heading", { name: "Tavily" });
  const tavilyForm = formFor("Tavily");
  expect(
    (tavilyForm.getByLabelText("Endpoint") as HTMLInputElement).value,
  ).toBe("https://api.tavily.com");
  expect(tavilyForm.getByText("API key is required")).toBeTruthy();
  expect(formFor("Exa").getByText("Ready")).toBeTruthy();

  fireEvent.change(tavilyForm.getByLabelText("Instructions (Markdown)"), {
    target: { value: "Use Tavily and cite sources." },
  });
  fireEvent.change(tavilyForm.getByLabelText("API key"), {
    target: { value: "tvly-secret" },
  });
  fireEvent.click(
    tavilyForm.getByRole("button", { name: "Save settings and key" }),
  );
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/integrations/{integration_id}",
      expect.objectContaining({
        params: { path: { integration_id: "tavily" } },
        body: {
          endpoint: "https://api.tavily.com",
          skill_body: "Use Tavily and cite sources.",
          api_key: "tvly-secret",
        },
      }),
    ),
  );
  expect(mocks.patch).toHaveBeenCalledTimes(1);
  expect((tavilyForm.getByLabelText("API key") as HTMLInputElement).value).toBe(
    "",
  );

  // Reloading with the saved state reports a stored key and the saved
  // instructions while leaving the key field empty.
  cleanup();
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/integrations"
          ? [
              entry,
              {
                ...tavily,
                skill_id: "tavily-skill",
                skill_body: "Use Tavily and cite sources.",
                has_api_key: true,
                status: "ready" as const,
              },
            ]
          : { items: [skill], next_cursor: null },
    }),
  );
  renderPage();
  await screen.findByRole("heading", { name: "Tavily" });
  const reloaded = formFor("Tavily");
  expect((reloaded.getByLabelText("API key") as HTMLInputElement).value).toBe(
    "",
  );
  expect(
    (reloaded.getByLabelText("Instructions (Markdown)") as HTMLTextAreaElement)
      .value,
  ).toBe("Use Tavily and cite sources.");
  expect(reloaded.getByText("Ready")).toBeTruthy();
  expect(reloaded.getByRole("button", { name: "Clear key" })).toBeTruthy();
});
