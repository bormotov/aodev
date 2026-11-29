// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Root } from "./App";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  capabilities: [] as string[],
  workspaceId: null as string | null,
}));
vi.mock("./api/client", async (original) => ({
  ...(await original()),
  createApi: (
    _baseUrl: string,
    _token: string,
    onUnauthorized: () => void,
  ) => ({
    GET: async (...args: unknown[]) => {
      const result = await mocks.get(...args);
      if (result?.response?.status === 401) onUnauthorized();
      return result;
    },
  }),
}));
const clearConnection = vi.hoisted(() => vi.fn());
vi.mock("./features/connection/Connection", () => ({
  consumeLoginFragment: () => {},
  clearConnection,
  useRequestStatus: () => "unknown",
  Connection: ({ onConnect }: { onConnect: (value: object) => void }) => (
    <button
      type="button"
      onClick={() =>
        onConnect({
          baseUrl: "",
          token: "",
          implementation: "test",
          version: "1",
          capabilities: mocks.capabilities,
          active_workspace_id: mocks.workspaceId,
        })
      }
    >
      Connect
    </button>
  ),
}));
vi.mock("./features/sessions/Sessions", () => ({
  Sessions: () => (
    <details>
      <summary>Session navigation</summary>
    </details>
  ),
}));
vi.mock("./features/sessions/NewChat", () => ({
  NewChat: ({ notice, onRetry }: { notice?: string; onRetry?: () => void }) => (
    <main>
      <h2>New chat</h2>
      {notice && (
        <p role="alert">
          {notice}
          <button type="button" onClick={onRetry}>
            Retry
          </button>
        </p>
      )}
    </main>
  ),
}));
vi.mock("./features/agents/Agents", () => ({
  Agents: () => <h1>Agents page</h1>,
}));
vi.mock("./features/skills/Skills", () => ({
  Skills: () => <h1>Skills page</h1>,
}));
vi.mock("./features/integrations/Integrations", async (importOriginal) => ({
  ...(await importOriginal()),
  Integrations: () => <h1>Integrations page</h1>,
}));
vi.mock("./features/chat/Chat", () => ({
  Chat: ({
    onMissing,
    sessionId,
  }: {
    onMissing: (id: string) => void;
    sessionId: string;
  }) => (
    <button type="button" onClick={() => onMissing(sessionId)}>
      Mark missing
    </button>
  ),
}));
beforeEach(() => {
  window.history.replaceState(null, "", "/");
  mocks.get.mockReset();
  mocks.capabilities = [];
  mocks.workspaceId = null;
  mocks.get.mockResolvedValue({
    data: { items: [] },
    response: { status: 200 },
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

it("shows an unknown route with sign-in and a link to sessions once connected", () => {
  window.history.replaceState(null, "", "/#/unknown");
  render(<Root />);
  expect(screen.getByText("Page not found")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Connect" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(screen.getByText("Page not found")).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "Back to sessions" }).getAttribute("href"),
  ).toBe("#/");
});

it("offers sign-in with a missing-session view after signing out", () => {
  window.history.replaceState(null, "", "/#/sessions/missing");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  fireEvent.click(screen.getByRole("button", { name: "Mark missing" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(screen.getByText("Session not found")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Connect" })).toBeTruthy();
});

it("opens the narrow drawer with focus and returns focus on Escape", async () => {
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  const button = screen.getByRole("button", { name: "Sessions" });
  fireEvent.click(button);
  expect(document.activeElement?.textContent).toBe("Session navigation");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(document.activeElement).toBe(button);
  expect(button.getAttribute("aria-expanded")).toBe("false");
  await waitFor(() => expect(mocks.get).toHaveBeenCalled());
});

it("clears credentials and returns to sign-in on sign-out", () => {
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(clearConnection).toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Connect" })).toBeTruthy();
});

it("resolves the landing route to the latest session without a new history entry", async () => {
  mocks.get.mockResolvedValue({
    data: { items: [{ id: "latest" }] },
    response: { status: 200 },
  });
  const replace = vi.spyOn(window.history, "replaceState");
  const push = vi.spyOn(window.history, "pushState");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() => expect(window.location.hash).toBe("#/sessions/latest"));
  expect(replace).toHaveBeenCalledWith(null, "", "#/sessions/latest");
  expect(push).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Mark missing" })).toBeTruthy();
});

it("opens new chat when the server has no sessions", async () => {
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(await screen.findByRole("heading", { name: "New chat" })).toBeTruthy();
  expect(window.location.hash).toBe("#/new");
  expect(mocks.get).toHaveBeenCalledWith("/sessions", {
    params: { query: { limit: 1 } },
  });
});

it("keeps the Agents route unavailable without issuing agent requests", async () => {
  window.history.replaceState(null, "", "/#/agents");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByText(
      "Agent management and new chat are unavailable on this server.",
    ),
  ).toBeTruthy();
  expect(
    screen
      .getByRole("navigation", { name: "Primary navigation" })
      .querySelector('a[href="#/agents"]'),
  ).toBeNull();
  expect(mocks.get).not.toHaveBeenCalledWith("/agents", expect.anything());
});

it("opens a direct Agents route inside the shell when the capability is present", async () => {
  window.history.replaceState(null, "", "/#/agents");
  mocks.capabilities = ["agents"];
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByRole("heading", { name: "Agents page" }),
  ).toBeTruthy();
  expect(
    screen
      .getByRole("main")
      .contains(screen.getByRole("heading", { name: "Agents page" })),
  ).toBe(true);
  expect(
    screen
      .getByRole("navigation", { name: "Primary navigation" })
      .querySelector('a[href="#/agents"]')
      ?.getAttribute("aria-current"),
  ).toBe("page");
});

it("keeps the Skills route unavailable without issuing Skill requests", async () => {
  window.history.replaceState(null, "", "/#/skills");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByText("Skill management is unavailable on this server."),
  ).toBeTruthy();
  expect(mocks.get).not.toHaveBeenCalledWith("/skills", expect.anything());
});

it.each([
  { capabilities: [], workspaceId: "workspace-a" },
  { capabilities: ["projects"], workspaceId: null },
])("requires both the projects capability and an active workspace", (info) => {
  window.history.replaceState(null, "", "/#/projects");
  Object.assign(mocks, info);
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    screen.getByText("Project management is unavailable for this connection."),
  ).toBeTruthy();
  expect(mocks.get).not.toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects",
    expect.anything(),
  );
});

it("opens Projects inside the shell on direct navigation and reload", async () => {
  window.history.replaceState(null, "", "/#/projects");
  mocks.capabilities = ["projects"];
  mocks.workspaceId = "workspace-a";
  mocks.get.mockResolvedValue({ data: { items: [], next_cursor: null } });
  for (let attempt = 0; attempt < 2; attempt++) {
    const view = render(<Root />);
    fireEvent.click(screen.getByRole("button", { name: "Connect" }));
    const heading = screen.getByRole("heading", { name: "Projects" });
    expect(screen.getByRole("main").contains(heading)).toBe(true);
    expect(document.activeElement).toBe(heading);
    expect(await screen.findByText("No projects yet.")).toBeTruthy();
    expect(window.location.hash).toBe("#/projects");
    view.unmount();
  }
});

it("opens a direct Skills route inside the shell when the capability is present", async () => {
  window.history.replaceState(null, "", "/#/skills");
  mocks.capabilities = ["skills"];
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByRole("heading", { name: "Skills page" }),
  ).toBeTruthy();
  expect(
    screen
      .getByRole("main")
      .contains(screen.getByRole("heading", { name: "Skills page" })),
  ).toBe(true);
});

it("opens a legacy Integrations bookmark as the System Integrations tab", async () => {
  window.history.replaceState(null, "", "/#/integrations");
  mocks.capabilities = ["integrations"];
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "test",
          version: "1",
          capabilities: mocks.capabilities,
        },
        response: { status: 200 },
      };
    }
    if (path === "/backends")
      return { data: { backends: [] }, response: { status: 200 } };
    if (path === "/integrations")
      return { data: [], response: { status: 200 } };
    if (path === "/sessions")
      return { data: { items: [] }, response: { status: 200 } };
    return { data: undefined, response: { status: 200 } };
  });
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await vi.waitFor(() =>
    expect(window.location.hash).toBe("#/system#integrations"),
  );
  await screen.findByRole("tab", { name: /Integrations/ });
  expect(
    screen
      .getByRole("tab", { name: /Integrations/ })
      .getAttribute("aria-selected"),
  ).toBe("true");
  await vi.waitFor(() =>
    expect(mocks.get).toHaveBeenCalledWith("/integrations"),
  );
});

it("falls back to the default System tab without an integrations request when unsupported", async () => {
  window.history.replaceState(null, "", "/#/integrations");
  mocks.capabilities = [];
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "test",
          version: "1",
          capabilities: mocks.capabilities,
        },
        response: { status: 200 },
      };
    }
    if (path === "/backends")
      return { data: { backends: [] }, response: { status: 200 } };
    if (path === "/sessions")
      return { data: { items: [] }, response: { status: 200 } };
    return { data: undefined, response: { status: 200 } };
  });
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await vi.waitFor(() =>
    expect(window.location.hash).toBe("#/system#integrations"),
  );
  await screen.findByRole("tab", { name: "System" });
  expect(mocks.get).not.toHaveBeenCalledWith("/integrations");
});

it("keeps new chat usable with a retry banner when the lookup fails", async () => {
  mocks.get
    .mockResolvedValueOnce({ data: undefined, response: { status: 500 } })
    .mockResolvedValueOnce({ data: { items: [] }, response: { status: 200 } });
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Could not open your latest session.",
  );
  expect(window.location.hash).toBe("");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(window.location.hash).toBe("#/new"));
});

it("treats a network failure like any other lookup failure", async () => {
  mocks.get.mockRejectedValue(new TypeError("offline"));
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Could not open your latest session.",
  );
});

it("returns to sign-in when the landing lookup is unauthorized", async () => {
  mocks.get.mockResolvedValue({ data: undefined, response: { status: 401 } });
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Connect" })).toBeTruthy(),
  );
  expect(screen.queryByText("Could not open your latest session.")).toBeNull();
});

it("does not redirect after navigating away during the landing lookup", async () => {
  let release: (value: unknown) => void = () => {};
  mocks.get.mockReturnValue(
    new Promise((resolve) => {
      release = resolve;
    }),
  );
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() => expect(mocks.get).toHaveBeenCalledOnce());
  window.history.replaceState(null, "", "#/system");
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  expect(await screen.findByRole("heading", { name: "System" })).toBeTruthy();
  release({ data: { items: [{ id: "late" }] }, response: { status: 200 } });
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(window.location.hash).toBe("#/system");
  expect(screen.queryByRole("button", { name: "Mark missing" })).toBeNull();
});

it("does not resolve the landing route on a deep link", async () => {
  window.history.replaceState(null, "", "/#/sessions/deep");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByRole("button", { name: "Mark missing" }),
  ).toBeTruthy();
  expect(mocks.get).not.toHaveBeenCalled();
});
