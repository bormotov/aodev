// @vitest-environment jsdom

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
  Agents: ({ selectedId }: { selectedId?: string }) => (
    <h1>{selectedId ? `Agent ${selectedId}` : "Agents page"}</h1>
  ),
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

it("opens a direct agent detail route inside the shell when the capability is present", async () => {
  window.history.replaceState(null, "", "/#/agents/writer");
  mocks.capabilities = ["agents"];
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByRole("heading", { name: "Agent writer" }),
  ).toBeTruthy();
  expect(
    screen
      .getByRole("navigation", { name: "Primary navigation" })
      .querySelector('a[href="#/agents"]')
      ?.getAttribute("aria-current"),
  ).toBe("page");
});

it("keeps an agent detail route unavailable without issuing agent requests", async () => {
  window.history.replaceState(null, "", "/#/agents/writer");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByText(
      "Agent management and new chat are unavailable on this server.",
    ),
  ).toBeTruthy();
  expect(mocks.get).not.toHaveBeenCalledWith("/agents", expect.anything());
  expect(mocks.get).not.toHaveBeenCalledWith(
    "/agents/{agent_id}",
    expect.anything(),
  );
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

it("opens an integration detail route inside the System Integrations tab", async () => {
  window.history.replaceState(null, "", "/#/system/integrations/exa");
  mocks.capabilities = ["integrations"];
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info")
      return {
        data: {
          implementation: "test",
          version: "1",
          capabilities: mocks.capabilities,
        },
        response: { status: 200 },
      };
    if (path === "/backends")
      return { data: { backends: [] }, response: { status: 200 } };
    if (path === "/integrations")
      return {
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            skill_body: null,
            has_api_key: true,
            status: "ready",
          },
        ],
        response: { status: 200 },
      };
    if (path === "/sessions")
      return { data: { items: [] }, response: { status: 200 } };
    return { data: undefined, response: { status: 200 } };
  });
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(await screen.findByRole("heading", { name: "Exa" })).toBeTruthy();
  expect(window.location.hash).toBe("#/system/integrations/exa");
  expect(
    screen
      .getByRole("tab", { name: /Integrations/ })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(
    screen.getByRole("link", { name: /Exa/ }).getAttribute("aria-current"),
  ).toBe("true");
});

it("treats a malformed integration detail id as an unknown route", async () => {
  window.history.replaceState(null, "", "/#/system/integrations/not%20an%20id");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(await screen.findByText("Page not found")).toBeTruthy();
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

const appliedPlan = {
  id: "previous",
  session_id: "deleted-chat",
  turn_id: "turn",
  proposer_id: "planner-17",
  approver_id: "reviewer-42",
  created_at: "2026-12-01T12:00:00Z",
  approved_at: "2026-12-01T12:15:00Z",
  validation_state: "validated",
  status: "applied",
  summary: "Create a Skill",
  proposed_items: [
    {
      key: "guide",
      kind: "skill",
      name: "Guide",
      description: "",
      body: "Write clearly.",
    },
  ],
  items: [
    { key: "guide", kind: "skill", state: "created", resource_id: "skill-1" },
  ],
};

it("opens applied-plan history from the drawer by keyboard and pages applied results", async () => {
  mocks.capabilities = ["agents", "skills", "projects", "change-plan-review"];
  mocks.workspaceId = "workspace";
  mocks.get.mockImplementation(async (path, options) => {
    if (path === "/change-plans") {
      expect(options.params.query.status).toBe("applied");
      return {
        data: options.params.query.cursor
          ? { items: [{ ...appliedPlan, id: "older" }], next_cursor: null }
          : { items: [appliedPlan], next_cursor: "older-page" },
      };
    }
    if (path === "/change-plans/{plan_id}") return { data: appliedPlan };
    throw new Error(`Unexpected request: ${path}`);
  });
  window.history.replaceState(null, "", "/#/agents");
  const user = userEvent.setup();
  render(<Root />);
  await user.click(screen.getByRole("button", { name: "Connect" }));
  const top = within(
    screen.getByRole("navigation", { name: "Primary navigation" }),
  );
  expect(top.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Agents",
    "Skills",
    "Projects",
  ]);
  const account = document.querySelector(".header-account");
  expect(account?.querySelectorAll("a")[0]?.textContent).toContain(
    "Planned config changes",
  );
  expect(account?.querySelectorAll("a")[1]?.textContent).toContain("System");
  const menu = screen.getByRole("button", { name: "Sessions" });
  await user.click(menu);
  expect(menu.getAttribute("aria-expanded")).toBe("true");
  const drawer = within(screen.getByRole("navigation", { name: "Sessions" }));
  drawer.getByRole("link", { name: "Applied change plans" }).focus();
  await user.keyboard("{Enter}");
  const title = await screen.findByRole("heading", {
    name: "Applied change plans",
  });
  expect(document.activeElement).toBe(title);
  expect(menu.getAttribute("aria-expanded")).toBe("false");
  expect(
    screen.getByRole("link", { name: "Plan previous" }).getAttribute("href"),
  ).toBe("#/change-plans/previous");
  await user.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByRole("link", { name: "Plan older" })).toBeTruthy();
  await user.click(screen.getByRole("link", { name: "Plan previous" }));
  const auditTitle = await screen.findByRole("heading", {
    name: "Applied change plan",
  });
  expect(document.activeElement).toBe(auditTitle);
  expect(await screen.findByText("reviewer-42")).toBeTruthy();
});

it("reopens an applied audit URL without loading the deleted source chat", async () => {
  mocks.capabilities = ["change-plan-review"];
  mocks.get.mockResolvedValueOnce({ data: appliedPlan });
  window.history.replaceState(null, "", "/#/change-plans/previous");
  const first = render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(await screen.findByText("reviewer-42")).toBeTruthy();
  expect(screen.getByText("planner-17", { exact: false })).toBeTruthy();
  expect(document.querySelector("time")?.dateTime).toBe(
    appliedPlan.approved_at,
  );
  expect(screen.getByText("skill-1")).toBeTruthy();
  expect(
    screen.queryByRole("button", {
      name: /^(Apply|Decline|Resume application)$/,
    }),
  ).toBeNull();
  first.unmount();
  mocks.get.mockResolvedValueOnce({ data: appliedPlan });
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByRole("heading", { name: "Skill · Guide" }),
  ).toBeTruthy();
  expect(
    mocks.get.mock.calls.filter(([path]) => path === "/change-plans/{plan_id}"),
  ).toHaveLength(2);
  expect(
    mocks.get.mock.calls.filter(([path]) => path === "/change-plans"),
  ).toHaveLength(2);
  expect(mocks.get).not.toHaveBeenCalledWith("/sessions", expect.anything());
});

it("shows an unavailable audit route without making plan requests when the capability is absent", async () => {
  window.history.replaceState(null, "", "/#/change-plans/previous");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    screen.getByText(
      "Applied change plan history is unavailable on this server.",
    ),
  ).toBeTruthy();
  expect(
    screen.queryByRole("link", { name: "Applied change plans" }),
  ).toBeNull();
  expect(mocks.get).not.toHaveBeenCalled();
});

it("hides the top applied-plan link after an empty history response", async () => {
  mocks.capabilities = ["change-plan-review"];
  mocks.get.mockImplementation(async (path) => {
    if (path === "/change-plans")
      return { data: { items: [], next_cursor: null } };
    throw new Error(`Unexpected request: ${path}`);
  });
  window.history.replaceState(null, "", "/#/agents");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() =>
    expect(
      screen.queryByRole("link", { name: "Planned config changes" }),
    ).toBeNull(),
  );
  expect(
    screen.queryByRole("link", { name: "Planned config changes" }),
  ).toBeNull();
  await userEvent
    .setup()
    .click(screen.getByRole("button", { name: "Sessions" }));
  expect(
    screen.getByRole("link", { name: "Applied change plans" }),
  ).toBeTruthy();
});

it("keeps the top applied-plan link while history is loading or fails", async () => {
  mocks.capabilities = ["change-plan-review"];
  let rejectRead: ((error: Error) => void) | undefined;
  mocks.get.mockImplementation((path) => {
    if (path === "/change-plans")
      return new Promise((_resolve, reject) => {
        rejectRead = reject;
      });
    throw new Error(`Unexpected request: ${path}`);
  });
  window.history.replaceState(null, "", "/#/agents");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  const link = await screen.findByRole("link", {
    name: "Planned config changes",
  });
  expect(link).toBeTruthy();
  await waitFor(() => expect(rejectRead).toBeDefined());
  rejectRead?.(new Error("offline"));
  await waitFor(() =>
    expect(mocks.get).toHaveBeenCalledWith("/change-plans", expect.anything()),
  );
  expect(
    screen.getByRole("link", { name: "Planned config changes" }),
  ).toBeTruthy();
});

it("does not request applied plans without enhanced review capability", async () => {
  mocks.capabilities = ["agents"];
  window.history.replaceState(null, "", "/#/agents");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  await waitFor(() =>
    expect(screen.getByRole("heading", { name: "Agents page" })).toBeTruthy(),
  );
  expect(mocks.get).not.toHaveBeenCalledWith(
    "/change-plans",
    expect.anything(),
  );
  expect(
    screen.queryByRole("link", { name: "Planned config changes" }),
  ).toBeNull();
});

it.each([
  404, 200,
])("shows a missing audit state for an inaccessible or unapplied plan (%i)", async (status) => {
  mocks.capabilities = ["change-plan-review"];
  mocks.get.mockResolvedValueOnce({
    response: { status },
    data:
      status === 200 ? { ...appliedPlan, status: "pending_review" } : undefined,
  });
  window.history.replaceState(null, "", "/#/change-plans/previous");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(
    await screen.findByText("Applied change plan not found."),
  ).toBeTruthy();
  expect(screen.queryByText("reviewer-42")).toBeNull();
});

it.each([
  false,
  true,
])("loads a bookmarked project card by decoded IDs (missing: %s)", async (missing) => {
  const workspaceId = "board-workspace";
  const projectId = missing ? "missing-card-project" : "card-project";
  const cardId = "card-1";
  const card = {
    id: cardId,
    column_id: "doing",
    title: "Release notes",
    description: "For Friday",
    taker: null,
  };
  const response = { status: 200 };
  mocks.workspaceId = workspaceId;
  mocks.capabilities = ["projects", "project-kanban-board"];
  mocks.get.mockImplementation(async (path: string) => {
    if (path.endsWith("/board/cards/{card_id}")) {
      return missing ? { response: { status: 404 } } : { response, data: card };
    }
    if (path.endsWith("/board")) {
      return {
        response,
        data: {
          project_id: projectId,
          cards: missing ? [] : [card],
          columns: [{ id: "doing", label: "Review" }],
          transitions: [
            {
              source_column_id: "doing",
              action: "finish",
              destination_column_id: "done",
            },
          ],
        },
      };
    }
    return {
      response,
      data: { id: projectId, name: "Release", board_enabled: true },
    };
  });
  window.history.replaceState(
    null,
    "",
    `/#/projects/board%2Dworkspace/${projectId}/board/cards/card%2D1`,
  );
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  if (missing) {
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Project card unavailable.",
    );
    expect(screen.queryByText("Release notes")).toBeNull();
  } else {
    expect(
      await screen.findByRole("heading", { name: "Release notes" }),
    ).toBeTruthy();
    expect(screen.getByText("Review")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Finish" })).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Release board" }).getAttribute("href"),
    ).toBe("#/projects/board-workspace/card-project/board");
  }
  expect(mocks.get).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}",
    expect.objectContaining({
      params: {
        path: {
          workspace_id: workspaceId,
          project_id: projectId,
          card_id: cardId,
        },
      },
    }),
  );
});
