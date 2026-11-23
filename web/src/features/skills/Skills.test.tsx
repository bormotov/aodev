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
import { Skills } from "./Skills";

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
  token: "",
  implementation: "test",
  version: "1",
  capabilities: ["skills"],
};
const row = {
  id: "s1",
  name: "Writer",
  description: "Draft text",
  body: "",
  project_label: "internal",
};
function renderSkills() {
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <Skills connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.get.mockResolvedValue({ data: { items: [row], next_cursor: null } });
  mocks.post.mockResolvedValue({
    data: { ...row, id: "s2" },
    response: { status: 201 },
  });
  mocks.patch.mockResolvedValue({ data: row, response: { status: 200 } });
});
afterEach(cleanup);

it("creates a Skill with an empty Markdown body", async () => {
  renderSkills();
  await screen.findByText("Writer");
  fireEvent.click(screen.getByRole("button", { name: "Create Skill" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: " Empty body " },
  });
  fireEvent.change(screen.getByLabelText("Description"), {
    target: { value: "No instructions" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/skills", {
      body: {
        name: " Empty body ",
        description: "No instructions",
        body: "",
        project_label: null,
      },
    }),
  );
});

it("omits reserved project_label while editing a Skill", async () => {
  renderSkills();
  await screen.findByText("Writer");
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Description"), {
    target: { value: "Updated" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/skills/{skill_id}",
      expect.objectContaining({
        params: { path: { skill_id: "s1" } },
        body: { description: "Updated" },
      }),
    ),
  );
});

it("retains entered values and reports API validation problems", async () => {
  mocks.post.mockResolvedValue({
    data: undefined,
    error: {
      title: "Invalid name",
      detail: "Name already exists",
      code: "skill_name_conflict",
    },
    response: { status: 409 },
  });
  renderSkills();
  await screen.findByText("Writer");
  fireEvent.click(screen.getByRole("button", { name: "Create Skill" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Duplicate" },
  });
  fireEvent.change(screen.getByLabelText("Description"), {
    target: { value: "Kept" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Name already exists")).toBeTruthy();
  expect(screen.getByLabelText("Name")).toHaveProperty("value", "Duplicate");
  expect(screen.getByLabelText("Description")).toHaveProperty("value", "Kept");
});

it("cancels deletion without a request and restores focus to its trigger", async () => {
  renderSkills();
  await screen.findByText("Writer");
  const trigger = screen.getByRole("button", { name: "Delete" });
  fireEvent.click(trigger);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(document.activeElement).toBe(trigger));
  expect(mocks.del).not.toHaveBeenCalled();
});

it("keeps a Skill after an attachment conflict and reports the reason", async () => {
  mocks.del.mockResolvedValue({
    response: { ok: false, status: 409 },
    error: { title: "Conflict", detail: "Attached", code: "skill_in_use" },
  });
  renderSkills();
  await screen.findByText("Writer");
  fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
  fireEvent.click(
    (await screen.findByRole("dialog")).querySelector(
      "button.btn-danger",
    ) as HTMLButtonElement,
  );
  expect(await screen.findByText(/including archived agents/)).toBeTruthy();
  expect(screen.getByText("Writer")).toBeTruthy();
});

it("deletes a detached Skill and moves focus to Create Skill", async () => {
  mocks.del.mockResolvedValue({ response: { ok: true, status: 204 } });
  mocks.get
    .mockResolvedValueOnce({ data: { items: [row], next_cursor: null } })
    .mockResolvedValue({ data: { items: [], next_cursor: null } });
  renderSkills();
  await screen.findByText("Writer");
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(
    dialog.querySelector("button.btn-danger") as HTMLButtonElement,
  );
  await waitFor(() => expect(mocks.del).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByText("Writer")).toBeNull());
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "Create Skill" }),
  );
});
