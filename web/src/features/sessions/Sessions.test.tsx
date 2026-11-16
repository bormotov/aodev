// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import session from "../../../../api/examples/session.example.json";
import { Sessions } from "./Sessions";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    PATCH: mocks.patch,
    DELETE: mocks.del,
  }),
}));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
};
function renderSessions() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const onSelect = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <Sessions
        connection={connection}
        selected=""
        onSelect={onSelect}
        onUnauthorized={() => {}}
      />
    </QueryClientProvider>,
  );
  return { onSelect };
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { query?: { cursor?: string } } },
    ) =>
      path === "/backends"
        ? { data: { backends: [{ id: "stub", kind: "stub" }] } }
        : {
            data: options?.params?.query?.cursor
              ? {
                  items: [{ ...session, id: "second", title: "Second" }],
                  next_cursor: null,
                }
              : { items: [session], next_cursor: "next" },
          },
  );
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("loads subsequent pages and links to new chat", async () => {
  renderSessions();
  expect(await screen.findByText(session.title)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Second")).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "New chat" }).getAttribute("href"),
  ).toBe("#/new");
});

it("renames and explains busy deletion", async () => {
  renderSessions();
  const rename = await screen.findByRole("button", { name: /^Rename/ });
  vi.spyOn(window, "prompt").mockReturnValue("New title");
  mocks.patch.mockResolvedValue({ response: { ok: true } });
  fireEvent.click(rename);
  await waitFor(() => expect(mocks.patch).toHaveBeenCalled());
  vi.spyOn(window, "confirm").mockReturnValue(true);
  mocks.del.mockResolvedValue({ response: { ok: false, status: 409 } });
  fireEvent.click(screen.getByRole("button", { name: /^Delete/ }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "running turn",
  );
});

it("shows an empty state", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { items: [], next_cursor: null },
  }));
  renderSessions();
  expect(await screen.findByText("No sessions yet.")).toBeTruthy();
});

it("groups loaded sessions by local date and filters with a limitation notice", async () => {
  const now = new Date();
  const today = {
    ...session,
    id: "today",
    title: "Today chat",
    updated_at: now.toISOString(),
  };
  const earlier = {
    ...session,
    id: "earlier",
    title: "Earlier chat",
    updated_at: new Date(now.getTime() - 3 * 86_400_000).toISOString(),
  };
  mocks.get.mockImplementation(async () => ({
    data: { items: [today, earlier], next_cursor: null },
  }));
  renderSessions();
  expect(await screen.findByText("Today chat")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Today" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Previous 7 days" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "earlier" },
  });
  expect(screen.getByText("Earlier chat")).toBeTruthy();
  expect(screen.queryByText("Today chat")).toBeNull();
  expect(screen.getByText(/Only loaded sessions are searched/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Filter sessions"), {
    target: { value: "no such session" },
  });
  expect(screen.getByText("No loaded sessions match.")).toBeTruthy();
});

it("shows a loading state while sessions are pending", () => {
  mocks.get.mockImplementation(async () => new Promise(() => {}));
  renderSessions();
  expect(screen.getByText("Loading sessions…")).toBeTruthy();
});
