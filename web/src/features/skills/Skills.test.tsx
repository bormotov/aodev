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
import { resolveRoute } from "../../app/routes";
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
function renderSkills(initialHash = "#/skills/managed/s1") {
  window.history.replaceState(null, "", `/${initialHash}`);
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  vi.spyOn(client, "invalidateQueries");
  const onUnauthorized = () => {};
  const rendered = render(
    <QueryClientProvider client={client}>
      <Skills
        connection={connection}
        onUnauthorized={onUnauthorized}
        selected={
          resolveRoute(initialHash) as Extract<
            ReturnType<typeof resolveRoute>,
            { name: "skills" }
          >
        }
      />
    </QueryClientProvider>,
  );
  return {
    client,
    unmount: rendered.unmount,
    select(hash: string) {
      window.history.replaceState(null, "", `/${hash}`);
      rendered.rerender(
        <QueryClientProvider client={client}>
          <Skills
            connection={connection}
            onUnauthorized={onUnauthorized}
            selected={
              resolveRoute(hash) as Extract<
                ReturnType<typeof resolveRoute>,
                { name: "skills" }
              >
            }
          />
        </QueryClientProvider>,
      );
    },
  };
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
  const { select } = renderSkills();
  await screen.findByRole("heading", { name: "Edit Skill" });
  expect(screen.getAllByText("Global").length).toBeGreaterThan(0);
  fireEvent.click(
    screen.getByRole("button", { name: "Load more project Skills" }),
  );
  expect(await screen.findByText("Review")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: /ReviewService/ }));
  select("#/skills/project/catalog-p1");
  expect(screen.getByText("Project: Service")).toBeTruthy();
  expect(screen.getByText("Read-only")).toBeTruthy();
  expect(mocks.get).toHaveBeenCalledWith(
    "/skill-catalog",
    expect.objectContaining({
      params: { query: { limit: 50, cursor: "page-2" } },
    }),
  );
});

it("keeps catalog groups ordered, omits unsupported groups, and shows an empty prompt", async () => {
  renderSkills("#/skills");
  expect(
    await screen.findByText("Select a Skill from the list to see its details."),
  ).toBeTruthy();
  expect(
    screen
      .getAllByRole("region")
      .map((region) => region.getAttribute("aria-labelledby")),
  ).toEqual(["managed-skills-heading"]);
});

it("orders all supported catalog groups independently", async () => {
  connection.capabilities = ["skills", "project-skill-catalog", "disk-skills"];
  mocks.get.mockImplementation(async (path: string) =>
    path === "/skill-catalog"
      ? { data: { items: [], next_cursor: null } }
      : { data: { items: [], next_cursor: null } },
  );
  renderSkills("#/skills");
  await waitFor(() => expect(screen.getAllByRole("region")).toHaveLength(3));
  expect(
    screen
      .getAllByRole("region")
      .map((region) => region.getAttribute("aria-labelledby")),
  ).toEqual([
    "managed-skills-heading",
    "project-skills-heading",
    "disk-skills-heading",
  ]);
});

it("sorts Skill names alphabetically within every catalog group", async () => {
  connection.capabilities = ["skills", "project-skill-catalog", "disk-skills"];
  connection.active_workspace_id = "w1";
  const managed = [
    { ...row, id: "m-z", name: "zebra" },
    { ...row, id: "m-10", name: "Skill 10" },
    { ...row, id: "m-2", name: "Skill 2" },
    { ...row, id: "m-a", name: "alpha" },
  ];
  const project = ["zebra", "alpha"].map((name) => ({
    id: `project-${name}`,
    name,
    description: "Project guide",
    origin: "project",
    scope_id: "p1",
    scope_label: "Project",
    skill_ref: `/w1/p1/${name}`,
  }));
  const disk = ["zebra", "alpha"].map((name) => ({
    id: `disk-${name}`,
    name,
    description: "Disk guide",
    origin: "project",
    scope_id: "p1",
    scope_label: "Project",
    source_layout: "flat",
    file_path: `${name}/SKILL.md`,
  }));
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/skills")
      return { data: { items: managed, next_cursor: null } };
    if (path === "/skill-catalog")
      return { data: { items: project, next_cursor: null } };
    if (path === "/disk-skills")
      return { data: { items: disk, next_cursor: null } };
    return { data: { items: [], next_cursor: null } };
  });

  renderSkills("#/skills");
  await waitFor(() => expect(screen.getAllByRole("region")).toHaveLength(3));
  await waitFor(() => expect(screen.getAllByRole("link")).toHaveLength(8));

  for (const [catalog, expected] of [
    ["Managed Skills", ["alpha", "Skill 2", "Skill 10", "zebra"]],
    ["Project Skills", ["alpha", "zebra"]],
    ["Disk Skills", ["alpha", "zebra"]],
  ] as const) {
    const list = within(
      screen.getByRole("region", { name: catalog }),
    ).getByRole("list", { name: catalog });
    expect(
      within(list)
        .getAllByRole("link")
        .map((link) => link.querySelector("strong")?.textContent),
    ).toEqual(expected);
  }
});

it("retains the selected draft when filtering hides its row", async () => {
  renderSkills();
  await screen.findByRole("heading", { name: "Edit Skill" });
  fireEvent.change(screen.getByLabelText("Description"), {
    target: { value: "Unsaved draft" },
  });
  const filter = screen.getByRole("searchbox", { name: "Filter Skills" });
  fireEvent.change(filter, { target: { value: "no match" } });
  expect(screen.getByText("No loaded Skills match the filter.")).toBeTruthy();
  expect(screen.getByLabelText("Description")).toHaveProperty(
    "value",
    "Unsaved draft",
  );
  fireEvent.change(filter, { target: { value: "" } });
  expect(screen.getByRole("link", { name: /WriterGlobal/ })).toBeTruthy();
});

it("resolves a managed Skill deep link on a later catalog page", async () => {
  const later = { ...row, id: "s2", name: "Later Skill" };
  mocks.get.mockImplementation(async (path: string, options) =>
    path === "/skills"
      ? options?.params?.query?.cursor
        ? { data: { items: [later], next_cursor: null } }
        : { data: { items: [row], next_cursor: "page-2" } }
      : { data: { items: [] } },
  );
  renderSkills("#/skills/managed/s2");
  expect(
    await screen.findByRole("heading", { name: "Edit Skill" }),
  ).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Later Skill" })).toBeTruthy();
  expect(
    screen
      .getByRole("link", { name: /Later SkillGlobal/ })
      .getAttribute("aria-current"),
  ).toBe("true");
  expect(mocks.get).toHaveBeenCalledWith(
    "/skills",
    expect.objectContaining({ params: { query: { cursor: "page-2" } } }),
  );
});

it("distinguishes a missing linked Skill from a failed page lookup and retries", async () => {
  const first = renderSkills("#/skills/managed/missing");
  expect(
    await screen.findByText(
      "This Skill is not available in the current catalog.",
    ),
  ).toBeTruthy();
  first.unmount();

  let failed = true;
  mocks.get.mockImplementation(async (path: string, options) => {
    if (path !== "/skills") return { data: { items: [] } };
    if (options?.params?.query?.cursor === "page-2" && failed)
      throw new Error("offline");
    return options?.params?.query?.cursor
      ? {
          data: {
            items: [{ ...row, id: "s2", name: "Recovered" }],
            next_cursor: null,
          },
        }
      : { data: { items: [row], next_cursor: "page-2" } };
  });
  const { unmount } = render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <Skills
        connection={connection}
        onUnauthorized={() => {}}
        selected={
          resolveRoute("#/skills/managed/s2") as Extract<
            ReturnType<typeof resolveRoute>,
            { name: "skills" }
          >
        }
      />
    </QueryClientProvider>,
  );
  expect((await screen.findAllByRole("alert")).length).toBeGreaterThan(0);
  failed = false;
  fireEvent.click(
    within(screen.getByRole("region", { name: "Managed Skills" })).getByRole(
      "button",
      { name: "Retry" },
    ),
  );
  expect(
    await screen.findByRole("heading", { name: "Recovered" }),
  ).toBeTruthy();
  unmount();
});

it("creates a Skill with an empty Markdown body", async () => {
  renderSkills();
  await screen.findByRole("heading", { name: "Edit Skill" });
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

it("cancels Skill creation without changing the current address", async () => {
  renderSkills("#/skills");
  fireEvent.click(await screen.findByRole("button", { name: "Create Skill" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(window.location.hash).toBe("#/skills");
  expect(mocks.post).not.toHaveBeenCalled();
  expect(
    screen.getByText("Select a Skill from the list to see its details."),
  ).toBeTruthy();
});

it("omits reserved project_label while editing a Skill", async () => {
  renderSkills();
  await screen.findByRole("heading", { name: "Edit Skill" });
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
  await screen.findByRole("heading", { name: "Edit Skill" });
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
  await screen.findByRole("heading", { name: "Edit Skill" });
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
  await screen.findByRole("heading", { name: "Edit Skill" });
  const trigger = screen.getByRole("button", { name: "Delete" });
  const actions = trigger.closest(".final-actions") as HTMLElement;
  expect(
    within(actions)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Save", "Delete", "Cancel"]);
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
  await screen.findByRole("heading", { name: "Edit Skill" });
  fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
  fireEvent.click(
    (await screen.findByRole("dialog")).querySelector(
      "button.btn-danger-fill",
    ) as HTMLButtonElement,
  );
  expect(await screen.findByText(/including archived agents/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Edit Skill" })).toBeTruthy();
});

it("deletes a detached Skill and moves focus to Create Skill", async () => {
  mocks.del.mockResolvedValue({ response: { ok: true, status: 204 } });
  mocks.get
    .mockResolvedValueOnce({ data: { items: [row], next_cursor: null } })
    .mockResolvedValue({ data: { items: [], next_cursor: null } });
  const { select } = renderSkills();
  await screen.findByRole("heading", { name: "Edit Skill" });
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(
    dialog.querySelector("button.btn-danger-fill") as HTMLButtonElement,
  );
  await waitFor(() => expect(mocks.del).toHaveBeenCalled());
  select("#/skills");
  await waitFor(() => expect(screen.queryByText("Writer")).toBeNull());
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "Create Skill" }),
  );
});

it("does not request the optional catalog from older servers", async () => {
  renderSkills();
  await screen.findByRole("heading", { name: "Edit Skill" });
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
    const { select } = renderSkills();
    const diskSection = await screen.findByRole("region", {
      name: "Disk Skills",
    });
    expect(
      within(diskSection)
        .getByRole("heading", { name: "Disk Skills" })
        .getAttribute("title"),
    ).toBe(
      "Read-only snapshot from server startup. Restart the server to refresh it.",
    );
    expect(
      within(diskSection).queryByText(
        "Read-only snapshot from server startup. Restart the server to refresh it.",
      ),
    ).toBeNull();
    expect(
      await within(
        screen.getByRole("list", { name: "Managed Skills" }),
      ).findByText("Writer"),
    ).toBeTruthy();
    expect(
      await within(diskSection).findByRole("link", { name: /Writer/ }),
    ).toBeTruthy();
    fireEvent.click(within(diskSection).getByRole("link", { name: /Writer/ }));
    select("#/skills/disk/disk-1");
    expect(await screen.findByText("Read-only")).toBeTruthy();
    expect(screen.getByText("Project · Project A")).toBeTruthy();
    expect(
      screen.getByText("Package · nested/SKILL.md (skill_id: disk-1)"),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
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
    const { select } = renderSkills();
    const section = await screen.findByRole("region", { name: "Disk Skills" });
    fireEvent.click(
      await within(section).findByRole("link", { name: /Guide/ }),
    );
    select("#/skills/disk/builtin-1");
    expect(await screen.findByRole("heading", { name: "Guide" })).toBeTruthy();
    expect(screen.getAllByText("Built-in").length).toBeGreaterThan(0);
    expect(screen.getByText("Read-only")).toBeTruthy();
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
    expect(screen.getAllByText("Writer").length).toBeGreaterThan(0);
  } finally {
    connection.capabilities.splice(
      connection.capabilities.indexOf("disk-skills"),
      1,
    );
  }
});

it("previews a workspace replacement safely and invalidates Skills and agent choices", async () => {
  connection.capabilities.push("skill-installation", "disk-skills");
  const invalidateClient = renderSkills().client;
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
  const replace = screen.getByRole("button", { name: "Replace Skill" });
  const actions = replace.closest(".final-actions") as HTMLElement;
  expect(
    within(actions)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Replace Skill", "Cancel"]);
  expect(replace.classList.contains("btn-danger-fill")).toBe(true);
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
    await screen.findByRole("heading", { name: "Edit Skill" });
  } finally {
    connection.capabilities.splice(
      connection.capabilities.indexOf("disk-skills"),
      1,
    );
  }
});

it("refreshes name-ordered pages after a rename and keeps the Skill selected", async () => {
  connection.capabilities = ["skills", "catalog-name-sort"];
  const second = { ...row, id: "s2", name: "Tool 2" };
  let current = row;
  mocks.get.mockImplementation(async (path: string) =>
    path === "/skills"
      ? { data: { items: [current, second], next_cursor: null } }
      : { data: current },
  );
  mocks.patch.mockImplementation(async () => {
    current = { ...row, name: "Apple" };
    return { data: current };
  });
  const { client } = renderSkills();
  await screen.findByRole("heading", { name: "Edit Skill" });
  const directory = within(
    screen.getByRole("region", { name: "Managed Skills" }),
  );
  expect(
    directory.getAllByRole("link").map((link) => link.textContent),
  ).toEqual([
    expect.stringContaining("Tool 2"),
    expect.stringContaining("Writer"),
  ]);
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Apple" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => {
    expect(
      directory.getAllByRole("link").map((link) => link.textContent),
    ).toEqual([
      expect.stringContaining("Apple"),
      expect.stringContaining("Tool 2"),
    ]);
  });
  expect(window.location.hash).toBe("#/skills/managed/s1");
  expect(client.invalidateQueries).toHaveBeenCalledWith({
    queryKey: ["skills", "server"],
  });
  expect(
    mocks.get.mock.calls.filter(
      ([path, options]) =>
        path === "/skills" && options?.params?.query?.sort === "name",
    ),
  ).toHaveLength(2);
});
