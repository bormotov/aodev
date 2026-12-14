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
  active_workspace_id: null as string | null,
};
const row = {
  id: "s1",
  name: "Writer",
  description: "Draft text",
  body: "",
  project_label: "internal",
};
function renderSkills() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <Skills connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  return client;
}
beforeEach(() => {
  vi.clearAllMocks();
  connection.capabilities = ["skills"];
  mocks.get.mockResolvedValue({ data: { items: [row], next_cursor: null } });
  mocks.post.mockResolvedValue({
    data: { ...row, id: "s2" },
    response: { status: 201 },
  });
  mocks.patch.mockResolvedValue({ data: row, response: { status: 200 } });
});
afterEach(cleanup);

it("labels managed Skills Global and shows paginated live project Skills read-only", async () => {
  connection.capabilities = ["skills", "project-skill-catalog"];
  connection.active_workspace_id = "w1";
  const entry = {
    id: "catalog-p1",
    name: "Review",
    description: "Project guide",
    origin: "project",
    scope_id: "p1",
    scope_label: "Service",
    skill_ref: "/w1/p1/Review",
  };
  mocks.get.mockImplementation((path: string, options) =>
    Promise.resolve(
      path === "/skill-catalog"
        ? options?.params?.query?.cursor
          ? { data: { items: [entry], next_cursor: null } }
          : { data: { items: [], next_cursor: "page-2" } }
        : { data: { items: [row], next_cursor: null } },
    ),
  );
  renderSkills();
  await screen.findByText("Writer");
  expect(screen.getByText("Global")).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "Load more project Skills" }),
  );
  expect(await screen.findByText("Review")).toBeTruthy();
  expect(screen.getByText("Project: Service")).toBeTruthy();
  expect(screen.getByText("Read-only")).toBeTruthy();
  expect(mocks.get).toHaveBeenCalledWith(
    "/skill-catalog",
    expect.objectContaining({
      params: { query: { limit: 50, cursor: "page-2" } },
    }),
  );
});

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
  expect(document.activeElement).toBe(
    screen.getByRole("heading", { name: "Edit Skill" }),
  );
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

it("shows direct Skill agents and referencing integrations without indirect agents", async () => {
  connection.capabilities = [
    "skills",
    "agents",
    "skill-references",
    "integrations",
  ];
  const skill = { ...row, skill_ref: "/Writer" };
  mocks.get.mockImplementation(async (path: string) => ({
    data:
      path === "/skills"
        ? { items: [skill], next_cursor: null }
        : path === "/agents"
          ? {
              items: [
                { id: "direct", name: "Direct agent", skill_refs: ["/Writer"] },
                {
                  id: "indirect",
                  name: "Indirect agent",
                  integration_ids: ["pending"],
                },
              ],
              next_cursor: null,
            }
          : path === "/integrations"
            ? [
                {
                  id: "pending",
                  name: "Pending integration",
                  skill_id: "s1",
                  status: "needs_api_key",
                },
              ]
            : { items: [], next_cursor: null },
  }));
  renderSkills();
  await screen.findByText("Writer");
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(
    await screen.findByRole("heading", {
      name: "Agents directly attaching this Skill (1)",
    }),
  ).toBeTruthy();
  expect(screen.getByText("Direct agent")).toBeTruthy();
  expect(screen.queryByText("Indirect agent")).toBeNull();
  expect(
    await screen.findByRole("heading", {
      name: "Integrations referencing this Skill (1)",
    }),
  ).toBeTruthy();
  expect(screen.getByText("Pending integration")).toBeTruthy();
  expect(screen.getByText("Unavailable")).toBeTruthy();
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

it("does not request the optional catalog from older servers", async () => {
  renderSkills();
  await screen.findByText("Writer");
  expect(mocks.get).toHaveBeenCalledTimes(1);
  expect(mocks.get).toHaveBeenCalledWith("/skills", expect.anything());
});

it("shows duplicate names in separate managed and read-only sections", async () => {
  const diskSkill = {
    id: "disk-1",
    name: row.name,
    description: "Disk description",
    origin: "project",
    scope_id: "scope-1",
    scope_label: "Project A",
    source_layout: "package",
    file_path: "nested/SKILL.md",
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/disk-skills"
      ? { data: { items: [diskSkill], next_cursor: null } }
      : { data: { items: [row], next_cursor: null } },
  );
  connection.capabilities.push("disk-skills");
  try {
    renderSkills();
    const diskSection = await screen.findByRole("region", {
      name: "Disk Skills",
    });
    expect(await screen.findAllByText("Writer")).toHaveLength(2);
    expect(within(diskSection).getByText("Read-only")).toBeTruthy();
    expect(within(diskSection).getByText("Project · Project A")).toBeTruthy();
    expect(
      within(diskSection).getByText(
        "Package · nested/SKILL.md (skill_id: disk-1)",
      ),
    ).toBeTruthy();
    expect(
      within(diskSection).queryByRole("button", { name: "Edit" }),
    ).toBeNull();
    expect(
      within(diskSection).queryByRole("button", { name: "Delete" }),
    ).toBeNull();
    expect(screen.getByRole("region", { name: "Managed Skills" })).toBeTruthy();
  } finally {
    connection.capabilities.splice(
      connection.capabilities.indexOf("disk-skills"),
      1,
    );
  }
});

it("opts into built-in entries and labels them read-only", async () => {
  const builtin = {
    id: "builtin-1",
    name: "Guide",
    description: "Application instructions",
    origin: "built-in",
    scope_label: "Built-in",
    source_layout: "flat",
    file_path: "guide.md",
    skill_ref: "/!/Guide",
  };
  mocks.get.mockImplementation(async (path: string) =>
    path === "/disk-skills"
      ? { data: { items: [builtin], next_cursor: null } }
      : { data: { items: [row], next_cursor: null } },
  );
  connection.capabilities.push("disk-skills", "built-in-skills");
  try {
    renderSkills();
    const section = await screen.findByRole("region", { name: "Disk Skills" });
    expect(await within(section).findByText("Guide")).toBeTruthy();
    expect(within(section).getByText("Built-in")).toBeTruthy();
    expect(within(section).getByText("Read-only")).toBeTruthy();
    expect(mocks.get).toHaveBeenCalledWith("/disk-skills", {
      params: { query: { limit: 50, include_built_in: true } },
    });
  } finally {
    connection.capabilities = connection.capabilities.filter(
      (capability) => !["disk-skills", "built-in-skills"].includes(capability),
    );
  }
});

it("loads disk pages independently and retries catalog failures", async () => {
  const diskSkill = {
    id: "disk-1",
    name: "Disk guide",
    description: "From disk",
    origin: "workspace",
    scope_id: "scope-1",
    scope_label: "Workspace A",
    source_layout: "flat",
    file_path: "guide.md",
  };
  let failed = true;
  mocks.get.mockImplementation(
    async (
      path: string,
      options?: { params?: { query?: { cursor?: string } } },
    ) => {
      if (path === "/disk-skills") {
        if (failed) throw new Error("offline");
        return options?.params?.query?.cursor
          ? { data: { items: [], next_cursor: null } }
          : { data: { items: [diskSkill], next_cursor: "next" } };
      }
      return { data: { items: [row], next_cursor: null } };
    },
  );
  connection.capabilities.push("disk-skills");
  try {
    renderSkills();
    const diskSection = await screen.findByRole("region", {
      name: "Disk Skills",
    });
    failed = false;
    fireEvent.click(
      await within(diskSection).findByRole("button", { name: "Retry" }),
    );
    await within(diskSection).findByText("Disk guide");
    fireEvent.click(
      within(diskSection).getByRole("button", { name: "Load more" }),
    );
    await waitFor(() =>
      expect(
        within(diskSection).queryByRole("button", { name: "Load more" }),
      ).toBeNull(),
    );
    expect(mocks.get).toHaveBeenCalledWith("/disk-skills", {
      params: { query: { limit: 50 } },
    });
  } finally {
    connection.capabilities.splice(
      connection.capabilities.indexOf("disk-skills"),
      1,
    );
  }
});

it("shows an independent empty state for disk Skills", async () => {
  mocks.get.mockImplementation(async (path: string) =>
    path === "/disk-skills"
      ? { data: { items: [], next_cursor: null } }
      : { data: { items: [row], next_cursor: null } },
  );
  connection.capabilities.push("disk-skills");
  try {
    renderSkills();
    await screen.findByText("No disk Skills were found at server startup.");
    expect(screen.getByText("Writer")).toBeTruthy();
  } finally {
    connection.capabilities.splice(
      connection.capabilities.indexOf("disk-skills"),
      1,
    );
  }
});

it("previews a workspace replacement safely and invalidates Skills and agent choices", async () => {
  connection.capabilities.push("skill-installation", "disk-skills");
  const invalidateClient = renderSkills();
  const preview = {
    id: "preview-1",
    expires_at: "2026-11-24T12:00:00Z",
    target: { kind: "workspace", workspace_id: "workspace-1" },
    provenance: {
      source_url: "https://github.com/example/skills/tree/main/guide",
      commit: "a".repeat(40),
    },
    name: "Imported guide",
    description: "A reviewed guide",
    body: '# Safe\n\n<img src="https://example.invalid/pixel">\n\n[link](javascript:alert(1))',
    files: ["guide/SKILL.md", "guide/references.md"],
    warnings: [{ reference: "run.sh", reason: "script" }],
    conflict: {
      replaceable: true,
      matches: [
        {
          id: "disk-existing",
          name: "Imported guide",
          path: ".agents/skills/old/SKILL.md",
        },
      ],
      affected_paths: [
        ".agents/skills/old/SKILL.md",
        ".agents/skills/old/old.md",
      ],
    },
  };
  mocks.get.mockImplementation((path: string) =>
    path === "/skill-install-targets"
      ? {
          data: {
            items: [
              { kind: "system", label: "System Skills" },
              {
                kind: "workspace",
                workspace_id: "workspace-1",
                label: "Active workspace",
              },
            ],
          },
        }
      : { data: { items: [row], next_cursor: null } },
  );
  mocks.post.mockImplementation((path: string) =>
    path === "/skill-install-previews"
      ? { data: preview, response: { status: 201 } }
      : {
          data: {
            kind: "workspace",
            skill: { ...preview, id: "disk-imported" },
          },
          response: { status: 200 },
        },
  );

  fireEvent.click(screen.getByRole("button", { name: "Install from link" }));
  await screen.findByLabelText("GitHub link");
  fireEvent.change(screen.getByLabelText("GitHub link"), {
    target: { value: "https://github.com/example/skills/tree/main/guide" },
  });
  fireEvent.change(screen.getByLabelText("Install target"), {
    target: { value: "workspace-1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Review import" }));

  expect(await screen.findByText("Imported guide")).toBeTruthy();
  expect(screen.getByText("run.sh").parentElement?.textContent).toContain(
    "script",
  );
  expect(screen.getByText(".agents/skills/old/old.md")).toBeTruthy();
  expect(screen.queryByRole("img")).toBeNull();
  expect(document.querySelector('a[href^="javascript:"]')).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Replace Skill" }));
  await screen.findByRole("status");
  expect(mocks.post).toHaveBeenCalledWith(
    "/skill-install-previews/{preview_id}/confirm",
    expect.objectContaining({
      params: { path: { preview_id: "preview-1" } },
      body: { action: "replace" },
    }),
  );
  await waitFor(() =>
    expect(invalidateClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["disk-skills", "server"],
    }),
  );
  expect(invalidateClient.invalidateQueries).toHaveBeenCalledWith({
    queryKey: ["agents", "server"],
  });
});

it("cancels a reviewed preview with Escape without confirming it", async () => {
  connection.capabilities.push("skill-installation");
  mocks.get.mockImplementation((path: string) =>
    path === "/skill-install-targets"
      ? { data: { items: [{ kind: "system", label: "System Skills" }] } }
      : { data: { items: [row], next_cursor: null } },
  );
  mocks.post.mockResolvedValue({
    data: {
      id: "preview-2",
      expires_at: "2026-11-24T12:00:00Z",
      target: { kind: "system" },
      provenance: {
        source_url: "https://github.com/example/skills",
        commit: "b".repeat(40),
      },
      name: "Imported",
      description: "Use this",
      body: "Instructions",
      files: ["SKILL.md"],
      warnings: [],
      conflict: null,
    },
    response: { status: 201 },
  });
  mocks.del.mockResolvedValue({ response: { status: 204 } });
  renderSkills();
  fireEvent.click(screen.getByRole("button", { name: "Install from link" }));
  await screen.findByLabelText("GitHub link");
  fireEvent.change(screen.getByLabelText("GitHub link"), {
    target: { value: "https://github.com/example/skills" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Review import" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(mocks.del).toHaveBeenCalledWith(
    "/skill-install-previews/{preview_id}",
    { params: { path: { preview_id: "preview-2" } } },
  );
  expect(mocks.post).not.toHaveBeenCalledWith(
    "/skill-install-previews/{preview_id}/confirm",
    expect.anything(),
  );
});

it("preserves the entered link and target after a retriable preview error", async () => {
  connection.capabilities.push("skill-installation");
  mocks.get.mockImplementation((path: string) =>
    path === "/skill-install-targets"
      ? {
          data: {
            items: [
              { kind: "system", label: "System Skills" },
              {
                kind: "workspace",
                workspace_id: "workspace-1",
                label: "Active workspace",
              },
            ],
          },
        }
      : { data: { items: [row], next_cursor: null } },
  );
  mocks.post.mockResolvedValueOnce({
    data: undefined,
    error: {
      title: "Unavailable",
      detail: "Try again",
      code: "skill_install_source_unavailable",
    },
    response: { status: 502 },
  });
  renderSkills();
  fireEvent.click(screen.getByRole("button", { name: "Install from link" }));
  await screen.findByLabelText("GitHub link");
  fireEvent.change(screen.getByLabelText("GitHub link"), {
    target: { value: "https://github.com/example/skills" },
  });
  fireEvent.change(screen.getByLabelText("Install target"), {
    target: { value: "workspace-1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Review import" }));
  expect(
    (await within(screen.getByRole("dialog")).findByRole("alert")).textContent,
  ).toBe("Try again");
  expect(screen.getByLabelText("GitHub link")).toHaveProperty(
    "value",
    "https://github.com/example/skills",
  );
  expect(screen.getByLabelText("Install target")).toHaveProperty(
    "value",
    "workspace-1",
  );
});

it("shows import provenance for managed Skills", async () => {
  mocks.get.mockResolvedValue({
    data: {
      items: [
        {
          ...row,
          provenance: {
            source_url: "https://github.com/example/skills",
            commit: "c".repeat(40),
          },
        },
      ],
      next_cursor: null,
    },
  });
  renderSkills();
  expect(
    await screen.findByRole("link", {
      name: "https://github.com/example/skills",
    }),
  ).toBeTruthy();
  expect(screen.getByText("c".repeat(40))).toBeTruthy();
});

it("shows a loading state for the disk catalog independently", async () => {
  mocks.get.mockImplementation((path: string) =>
    path === "/disk-skills"
      ? new Promise(() => {})
      : Promise.resolve({ data: { items: [row], next_cursor: null } }),
  );
  connection.capabilities.push("disk-skills");
  try {
    renderSkills();
    const diskSection = await screen.findByRole("region", {
      name: "Disk Skills",
    });
    expect(within(diskSection).getByText("Loading Skills…")).toBeTruthy();
    await screen.findByText("Writer");
  } finally {
    connection.capabilities.splice(
      connection.capabilities.indexOf("disk-skills"),
      1,
    );
  }
});
