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
import { NewChat } from "./NewChat";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({ GET: mocks.get, POST: mocks.post }),
}));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
};
function renderNewChat(onCreated = vi.fn(), props: object = {}) {
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <NewChat
        connection={connection}
        onCreated={onCreated}
        onUnauthorized={() => {}}
        {...props}
      />
    </QueryClientProvider>,
  );
  return onCreated;
}
beforeEach(() => {
  vi.clearAllMocks();
  for (const key of ["localStorage", "sessionStorage"]) {
    const data = new Map<string, string>();
    Object.defineProperty(window, key, {
      configurable: true,
      value: {
        getItem: (name: string) => data.get(name) ?? null,
        setItem: (name: string, value: string) => data.set(name, value),
        removeItem: (name: string) => data.delete(name),
        clear: () => data.clear(),
      },
    });
  }
});
afterEach(cleanup);

it("falls back to the first available backend when the stored one disappeared", async () => {
  window.localStorage.setItem("aodev.backend", "gone");
  mocks.get.mockResolvedValue({
    data: {
      backends: [
        { id: "stub", kind: "stub" },
        { id: "other", kind: "stub" },
      ],
    },
  });
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  const onCreated = renderNewChat();
  const select = (await screen.findByLabelText("Backend")) as HTMLSelectElement;
  await waitFor(() => expect(select.value).toBe("stub"));
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(session.id));
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { backend_id: "stub", system_prompt: "", max_steps: 8 },
  });
  expect(window.localStorage.getItem("aodev.backend")).toBe("stub");
});

it("preselects the last used backend and keeps the existing options", async () => {
  window.localStorage.setItem("aodev.backend", "other");
  mocks.get.mockResolvedValue({
    data: {
      backends: [
        { id: "stub", kind: "stub" },
        { id: "other", kind: "stub" },
      ],
    },
  });
  mocks.post.mockResolvedValue({ data: session, response: { ok: true } });
  const onCreated = renderNewChat();
  const select = (await screen.findByLabelText("Backend")) as HTMLSelectElement;
  await waitFor(() => expect(select.value).toBe("other"));
  fireEvent.change(screen.getByLabelText("System prompt"), {
    target: { value: "be concise" },
  });
  fireEvent.change(screen.getByLabelText("Maximum steps"), {
    target: { value: "3" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(session.id));
  expect(mocks.post).toHaveBeenCalledWith("/sessions", {
    body: { backend_id: "other", system_prompt: "be concise", max_steps: 3 },
  });
  expect(window.localStorage.getItem("aodev.backend")).toBe("other");
});

it("disables creation when no backend is available", async () => {
  mocks.get.mockResolvedValue({ data: { backends: [] } });
  renderNewChat();
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Create" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true),
  );
});

it("renders as a page without a footer", async () => {
  mocks.get.mockResolvedValue({ data: { backends: [] } });
  renderNewChat();
  expect(
    screen.getByRole("heading", { level: 1, name: "New chat" }),
  ).toBeTruthy();
  await waitFor(() =>
    expect(document.querySelector(".page-footer")).toBeNull(),
  );
});

it("shows a retry banner for a failed landing lookup", async () => {
  mocks.get.mockResolvedValue({ data: { backends: [] } });
  const onRetry = vi.fn();
  renderNewChat(vi.fn(), {
    notice: "Could not open your latest session.",
    onRetry,
  });
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Could not open your latest session.",
  );
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(onRetry).toHaveBeenCalledOnce();
});
