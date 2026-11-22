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
import { Agents } from "./Agents";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({ GET: mocks.get, POST: mocks.post, PATCH: mocks.patch }),
}));
const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["agents"],
};
function renderAgents() {
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <Agents connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) =>
      Promise.resolve(
        path === "/backends"
          ? {
              data: {
                backends: [
                  { id: "stub", model: "tiny" },
                  { id: "other", model: "other-model" },
                ],
              },
            }
          : options?.params?.query?.cursor
            ? {
                data: {
                  items: [
                    {
                      id: "b",
                      name: "Second",
                      backend_id: "stub",
                      model: null,
                      system_prompt: "",
                      max_steps: 8,
                      archived: true,
                    },
                  ],
                  next_cursor: null,
                },
              }
            : {
                data: {
                  items: [
                    {
                      id: "a",
                      name: "First",
                      backend_id: "stub",
                      model: null,
                      system_prompt: "",
                      max_steps: 8,
                      archived: false,
                    },
                  ],
                  next_cursor: "next",
                },
              },
      ),
  );
});
afterEach(cleanup);

it("loads multiple pages and shows active and archived records", async () => {
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Second")).toBeTruthy();
  expect(await screen.findByText(/Archived/)).toBeTruthy();
  expect(screen.getAllByRole("button", { name: "Edit" })).toHaveLength(1);
});

it("offers a retry after the agent list fails", async () => {
  let failed = false;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [] } });
    if (!failed) {
      failed = true;
      return Promise.reject(new Error("offline"));
    }
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  expect(await screen.findByText(/Could not load agents/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No agents yet.")).toBeTruthy();
});

it("creates with the backend default, empty prompt, and eight steps", async () => {
  mocks.post.mockResolvedValue({
    data: { id: "new" },
    response: { status: 201 },
  });
  renderAgents();
  await screen.findByText("First");
  fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: " Writer " },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post).toHaveBeenCalledWith("/agents", {
    body: {
      name: "Writer",
      backend_id: "stub",
      model: null,
      system_prompt: "",
      max_steps: 8,
    },
  });
});

it("sends changed edit fields as merge patch and archives after confirmation", async () => {
  mocks.patch.mockResolvedValue({
    data: { id: "a" },
    response: { status: 200 },
  });
  mocks.post.mockResolvedValue({
    data: { id: "a", archived: true },
    response: { status: 200 },
  });
  renderAgents();
  await screen.findByText("First");
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Renamed" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { name: "Renamed" },
      }),
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  expect(await screen.findByRole("dialog")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents/{agent_id}/archive", {
      params: { path: { agent_id: "a" } },
    }),
  );
});

it("clears an old explicit model when the backend changes", async () => {
  mocks.patch.mockResolvedValue({
    data: { id: "a" },
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? {
            data: {
              backends: [
                { id: "stub", model: "tiny" },
                { id: "other", model: "other-model" },
              ],
            },
          }
        : {
            data: {
              items: [
                {
                  id: "a",
                  name: "First",
                  backend_id: "stub",
                  model: "legacy-model",
                  system_prompt: "prompt",
                  max_steps: 8,
                  archived: false,
                },
              ],
              next_cursor: null,
            },
          },
    ),
  );
  renderAgents();
  await screen.findByText("First");
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Backend"), {
    target: { value: "other" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { backend_id: "other", model: null } }),
    ),
  );
});

it("cancels archive without mutation and keeps the row active after a failed archive", async () => {
  mocks.post.mockResolvedValue({ response: { status: 500 } });
  renderAgents();
  await screen.findByText("First");
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(mocks.post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Archive" }),
  );
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
});
