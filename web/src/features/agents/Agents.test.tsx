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
  active_workspace_id: null as string | null,
};

it("selects qualified global and project namesakes across catalog pages", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "project-skill-catalog",
  ];
  connection.active_workspace_id = "w";
  const managed = {
    id: "managed",
    name: "Review",
    description: "Global description",
    body: "",
    project_label: null,
    skill_ref: "/Review",
  };
  const workspace = {
    id: "disk-w",
    name: "Review",
    description: "Workspace description",
    origin: "workspace",
    scope_id: "w",
    scope_label: "Team",
    source_layout: "flat",
    file_path: "review.md",
    skill_ref: "/w/Review",
  };
  const project = {
    ...workspace,
    id: "disk-p",
    origin: "project",
    scope_id: "p",
    scope_label: "Service",
    description: "Project description",
    skill_ref: "/w/p/Review",
  };
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({ data: { items: [managed], next_cursor: null } });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? { items: [project], next_cursor: null }
          : { items: [workspace], next_cursor: "more" },
      });
    if (path === "/skill-catalog")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "live-project",
              name: "Review",
              description: "Live project description",
              origin: "project",
              scope_id: "p",
              scope_label: "Live Service",
              skill_ref: "/w/p/Review",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "created", name: "Created", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Reviewer" },
  });
  expect(
    (await screen.findByLabelText(/Review.*Global/)) as HTMLInputElement,
  ).toBeTruthy();
  expect(await screen.findByLabelText(/Review.*Workspace · Team/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Workspace" }));
  fireEvent.click(screen.getByRole("button", { name: "Project" }));
  fireEvent.click(
    await screen.findByLabelText(/Review.*Project · Live Service/),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_refs: ["/Review", "/w/p/Review"] }),
    }),
  );
  expect(mocks.post.mock.calls[0][1].body).not.toHaveProperty("skill_ids");
  connection.active_workspace_id = null;
});

it("shows saved executor parents including archived parents and explicit self selection", async () => {
  connection.capabilities = ["agents", "subagent-delegation"];
  const parent = agentFixture({
    id: "parent",
    name: "Archived parent",
    archived: true,
    delegation: { executors: [{ id: "target", description: "Target" }] },
  });
  const target = agentFixture({
    id: "target",
    name: "Target",
    delegation: { executors: [{ id: "target", description: "Self" }] },
  });
  const removed = agentFixture({ id: "removed", name: "Removed selection" });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/backends"
          ? { backends: [{ id: "stub" }] }
          : { items: [parent, target, removed], next_cursor: null },
    }),
  );
  renderAgents();
  await selectAgent("Target");
  expect(
    await screen.findByRole("heading", {
      name: "Agents selecting this executor (2)",
    }),
  ).toBeTruthy();
  const list = screen.getByRole("heading", {
    name: "Agents selecting this executor (2)",
  }).parentElement;
  expect(within(list as HTMLElement).getByText("Archived parent")).toBeTruthy();
  expect(within(list as HTMLElement).getByText("Target")).toBeTruthy();
  expect(
    within(list as HTMLElement).queryByText("Removed selection"),
  ).toBeNull();
  expect(within(list as HTMLElement).getByText("Archived")).toBeTruthy();
  connection.capabilities = ["agents"];
});

it("offers built-in references to workspace agents beside managed namesakes", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
    "agent-scope",
  ];
  connection.active_workspace_id = "w";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Guide",
              description: "User guide",
              body: "",
              project_label: null,
              skill_ref: "/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "builtin",
              name: "Guide",
              description: "Application guide",
              origin: "built-in",
              scope_label: "Built-in",
              source_layout: "flat",
              file_path: "guide.md",
              skill_ref: "/!/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "created", name: "Created", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Scoped reviewer" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  const managed = (await screen.findByLabelText(
    /Guide.*Global/,
  )) as HTMLInputElement;
  const builtIn = (await screen.findByLabelText(
    /Guide.*Built-in/,
  )) as HTMLInputElement;
  expect(managed.checked).toBe(true);
  expect(builtIn.checked).toBe(true);
  fireEvent.click(managed);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_refs: ["/!/Guide"] }),
    }),
  );
  connection.active_workspace_id = null;
});

it("filters Skill namesakes by source and resets to All", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
  ];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "m",
              name: "Guide",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "b",
              name: "Guide",
              description: "",
              origin: "built-in",
              scope_label: "Built-in",
              skill_ref: "/!/Guide",
            },
            {
              id: "w1",
              name: "Guide",
              description: "",
              origin: "workspace",
              scope_id: "w1",
              scope_label: "One",
              skill_ref: "/w1/Guide",
            },
            {
              id: "w2",
              name: "Guide",
              description: "",
              origin: "workspace",
              scope_id: "w2",
              scope_label: "Two",
              skill_ref: "/w2/Guide",
            },
            {
              id: "p",
              name: "Guide",
              description: "",
              origin: "project",
              scope_id: "p",
              scope_label: "Project",
              skill_ref: "/w1/p/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  for (const name of ["Built-in", "System", "Workspace", "Project"]) {
    expect(
      (await screen.findByRole("button", { name })).getAttribute(
        "aria-pressed",
      ),
    ).toBe("false");
  }
  fireEvent.click(screen.getByRole("button", { name: "Workspace" }));
  expect(await screen.findByLabelText(/Guide.*Workspace · One/)).toBeTruthy();
  expect(screen.getByLabelText(/Guide.*Workspace · Two/)).toBeTruthy();
  expect(screen.queryByLabelText(/Built-in/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Project" }));
  expect(screen.getByLabelText(/Guide.*Project/)).toBeTruthy();
  expect(screen.queryByLabelText(/Guide.*Global/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  expect(screen.getByLabelText(/Guide.*Global/)).toBeTruthy();
  expect(screen.getByLabelText(/Guide.*Built-in/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "System" }));
  expect(screen.getByLabelText(/Guide.*Global/)).toBeTruthy();
  expect(screen.queryByLabelText(/Guide.*Built-in/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  fireEvent.click(screen.getByRole("button", { name: "Built-in" }));
  expect(screen.getByLabelText(/Guide.*Built-in/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Built-in" }));
  expect(screen.getByLabelText(/Guide.*Global/)).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed"),
  ).toBe("true");
});

it("retains saved missing paths during an unrelated edit on a managed-only qualified server", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
  ];
  const agent = {
    id: "saved",
    name: "Saved",
    backend_id: "stub",
    model: null,
    system_prompt: "",
    max_steps: 100,
    archived: false,
    skill_refs: ["/missing/project/Review"],
  };
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/backends"
          ? { backends: [{ id: "stub" }] }
          : path === "/disk-skills"
            ? { items: [], next_cursor: null }
            : { items: path === "/agents" ? [agent] : [], next_cursor: null },
    }),
  );
  mocks.patch.mockResolvedValue({ data: agent });
  renderAgents();
  await openEdit("Saved");
  const savedRef = await screen.findByRole<HTMLInputElement>("checkbox", {
    name: /missing\/project\/Review/,
  });
  expect(savedRef.checked).toBe(true);
  fireEvent.click(await screen.findByRole("button", { name: "Workspace" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Renamed" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { name: "Renamed" } }),
    ),
  );
  expect(mocks.get.mock.calls.some(([path]) => path === "/disk-skills")).toBe(
    true,
  );
});

it("loads later disk and project pages while source filters are active", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "project-skill-catalog",
  ];
  connection.active_workspace_id = "w";
  const laterDisk = {
    id: "late-disk",
    name: "Late disk",
    description: "",
    origin: "project",
    scope_id: "p",
    scope_label: "Project",
    skill_ref: "/w/p/Late-disk",
  };
  const laterProject = {
    id: "late-project",
    name: "Late project",
    description: "",
    origin: "project",
    scope_id: "p",
    scope_label: "Project",
    skill_ref: "/w/p/Late-project",
  };
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? { items: [laterDisk], next_cursor: null }
          : { items: [], next_cursor: "disk-next" },
      });
    if (path === "/skill-catalog")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? { items: [laterProject], next_cursor: null }
          : { items: [], next_cursor: "project-next" },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.click(screen.getByRole("button", { name: "Project" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Load more disk Skills" }),
  );
  expect(await screen.findByLabelText(/Late disk/)).toBeTruthy();
  fireEvent.click(
    await screen.findByRole("button", { name: "Load more project Skills" }),
  );
  expect(await screen.findByLabelText(/Late project/)).toBeTruthy();
  connection.active_workspace_id = null;
});

it("preselects built-in and system Skills from later pages", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
  ];
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? {
              items: [
                {
                  id: "s2",
                  name: "Later system",
                  description: "",
                  body: "",
                  project_label: null,
                  skill_ref: "/Later system",
                },
              ],
              next_cursor: null,
            }
          : {
              items: [
                {
                  id: "s1",
                  name: "Earlier system",
                  description: "",
                  body: "",
                  project_label: null,
                  skill_ref: "/Earlier system",
                },
              ],
              next_cursor: "skills-next",
            },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? {
              items: [
                {
                  id: "b2",
                  name: "Later built-in",
                  description: "",
                  origin: "built-in",
                  scope_label: "Built-in",
                  skill_ref: "/!/Later built-in",
                },
              ],
              next_cursor: null,
            }
          : {
              items: [
                {
                  id: "b1",
                  name: "Earlier built-in",
                  description: "",
                  origin: "built-in",
                  scope_label: "Built-in",
                  skill_ref: "/!/Earlier built-in",
                },
              ],
              next_cursor: "disk-next",
            },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Defaults", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Defaults" },
  });
  for (const name of [
    /Earlier system/,
    /Later system/,
    /Earlier built-in/,
    /Later built-in/,
  ])
    await waitFor(() =>
      expect((screen.getByLabelText(name) as HTMLInputElement).checked).toBe(
        true,
      ),
    );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  const body = mocks.post.mock.calls[0][1].body;
  expect([...body.skill_refs].sort()).toEqual(
    [
      "/Earlier system",
      "/Later system",
      "/!/Earlier built-in",
      "/!/Later built-in",
    ].sort(),
  );
});

it("defaults workspace Skills without unrelated workspace entries", async () => {
  connection.capabilities = [
    "agents",
    "agent-scope",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
  ];
  connection.active_workspace_id = "w1";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Global skill",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Global skill",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "builtin",
              name: "Built skill",
              description: "",
              origin: "built-in",
              scope_label: "Built-in",
              skill_ref: "/!/Built skill",
            },
            {
              id: "own",
              name: "Workspace skill",
              description: "",
              origin: "workspace",
              scope_id: "w1",
              scope_label: "Team",
              skill_ref: "/w1/Workspace skill",
            },
            {
              id: "other",
              name: "Unrelated skill",
              description: "",
              origin: "workspace",
              scope_id: "w2",
              scope_label: "Other",
              skill_ref: "/w2/Unrelated skill",
            },
            {
              id: "project",
              name: "Project skill",
              description: "",
              origin: "project",
              scope_id: "p",
              scope_label: "Service",
              skill_ref: "/w1/p/Project skill",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Scoped", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Scoped" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  for (const name of [
    /Global skill/,
    /Built skill/,
    /Workspace skill/,
    /Project skill/,
  ])
    await waitFor(() =>
      expect((screen.getByLabelText(name) as HTMLInputElement).checked).toBe(
        true,
      ),
    );
  expect(screen.queryByLabelText(/Unrelated skill/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({
        skill_refs: [
          "/Global skill",
          "/!/Built skill",
          "/w1/Workspace skill",
          "/w1/p/Project skill",
        ],
      }),
    }),
  );
  connection.active_workspace_id = null;
});

it("reconciles Skill defaults across scope round trips", async () => {
  connection.capabilities = [
    "agents",
    "agent-scope",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
  ];
  connection.active_workspace_id = "w";
  const disk = [
    {
      id: "built",
      name: "Built",
      description: "",
      origin: "built-in",
      scope_label: "Built-in",
      skill_ref: "/!/Built",
    },
    {
      id: "mine",
      name: "Mine",
      description: "",
      origin: "workspace",
      scope_id: "w",
      scope_label: "Team",
      skill_ref: "/w/Mine",
    },
    {
      id: "project",
      name: "Project",
      description: "",
      origin: "project",
      scope_id: "p",
      scope_label: "Service",
      skill_ref: "/w/p/Project",
    },
  ];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Global",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Global",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: { items: disk, next_cursor: null },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Round", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Round" },
  });
  const project = (await screen.findByLabelText(/Project/)) as HTMLInputElement;
  expect(project.checked).toBe(false);
  fireEvent.click(project);
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  const mine = (await screen.findByLabelText(/Mine/)) as HTMLInputElement;
  await waitFor(() => expect(mine.checked).toBe(true));
  fireEvent.click(mine);
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "global" },
  });
  expect((screen.getByLabelText(/Project/) as HTMLInputElement).checked).toBe(
    true,
  );
  expect((screen.getByLabelText(/Mine/) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  expect((screen.getByLabelText(/Project/) as HTMLInputElement).checked).toBe(
    true,
  );
  expect((screen.getByLabelText(/Mine/) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  const body = mocks.post.mock.calls[0][1].body;
  expect(body.skill_refs).toEqual(
    expect.arrayContaining(["/Global", "/!/Built", "/w/p/Project"]),
  );
  expect(body.skill_refs).not.toContain("/w/Mine");
  connection.active_workspace_id = null;
});

it("retains a manual Skill that becomes ineligible and restores it", async () => {
  connection.capabilities = [
    "agents",
    "agent-scope",
    "skills",
    "skill-references",
    "disk-skills",
  ];
  connection.active_workspace_id = "w1";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Global",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Global",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "elsewhere",
              name: "Elsewhere",
              description: "",
              origin: "workspace",
              scope_id: "w2",
              scope_label: "Other",
              skill_ref: "/w2/Elsewhere",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Manual", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Manual" },
  });
  fireEvent.click(await screen.findByLabelText(/Elsewhere/));
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  const retained = (await screen.findByLabelText(
    /w2\/Elsewhere/,
  )) as HTMLInputElement;
  expect(retained.checked).toBe(true);
  expect(screen.getByText("This selected Skill is unavailable.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "global" },
  });
  expect((screen.getByLabelText(/Elsewhere/) as HTMLInputElement).checked).toBe(
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post.mock.calls[0][1].body.skill_refs).toEqual(
    expect.arrayContaining(["/Global", "/w2/Elsewhere"]),
  );
  connection.active_workspace_id = null;
});

it("keeps manual Skill exclusions when a later default page arrives", async () => {
  connection.capabilities = ["agents", "skills", "skill-references"];
  const later = deferred<{ data: unknown }>();
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return options?.params?.query?.cursor
        ? later.promise
        : Promise.resolve({
            data: {
              items: [
                {
                  id: "one",
                  name: "One",
                  description: "",
                  body: "",
                  project_label: null,
                  skill_ref: "/One",
                },
              ],
              next_cursor: "next",
            },
          });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Late", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Late" },
  });
  const one = (await screen.findByLabelText(/One/)) as HTMLInputElement;
  await waitFor(() => expect(one.checked).toBe(true));
  fireEvent.click(one);
  later.resolve({
    data: {
      items: [
        {
          id: "two",
          name: "Two",
          description: "",
          body: "",
          project_label: null,
          skill_ref: "/Two",
        },
      ],
      next_cursor: null,
    },
  });
  const two = (await screen.findByLabelText(/Two/)) as HTMLInputElement;
  await waitFor(() => expect(two.checked).toBe(true));
  expect((screen.getByLabelText(/one/i) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_refs: ["/Two"] }),
    }),
  );
});

it("waits for pending Skill defaults before saving", async () => {
  connection.capabilities = ["agents", "skills", "skill-references"];
  const firstPage = deferred<{ data: unknown }>();
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills") return firstPage.promise;
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Pending", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Pending" },
  });
  expect(await screen.findByText("Loading default Skills…")).toBeTruthy();
  expect(
    (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(mocks.post).not.toHaveBeenCalled();
  firstPage.resolve({
    data: {
      items: [
        {
          id: "pending",
          name: "Pending skill",
          description: "",
          body: "",
          project_label: null,
          skill_ref: "/Pending skill",
        },
      ],
      next_cursor: null,
    },
  });
  await waitFor(() =>
    expect(
      (screen.getByLabelText(/Pending skill/) as HTMLInputElement).checked,
    ).toBe(true),
  );
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_refs: ["/Pending skill"] }),
    }),
  );
});

it("keeps the draft and allows saving when Skill defaults fail", async () => {
  connection.capabilities = ["agents", "skills", "skill-references"];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills") return Promise.reject(new Error("offline"));
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Fallback", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(
    await screen.findByText(/Skill defaults may be incomplete/),
  ).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Fallback" },
  });
  expect(
    (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
      .disabled,
  ).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ name: "Fallback", skill_refs: [] }),
    }),
  );
});

it("keeps manual integration exclusions across workspace changes", async () => {
  connection.capabilities = ["agents", "agent-scope", "integrations"];
  connection.active_workspace_id = "w";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
          {
            id: "other",
            name: "Other",
            endpoint: "https://other.example",
            skill_id: null,
            has_api_key: false,
            status: "needs_api_key",
          },
        ],
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Integrated", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Integrated" },
  });
  const exa = (await screen.findByLabelText(/Exa/)) as HTMLInputElement;
  const other = (await screen.findByLabelText(/Other/)) as HTMLInputElement;
  expect(exa.checked).toBe(true);
  expect(other.checked).toBe(true);
  fireEvent.click(other);
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  expect((screen.getByLabelText(/Other/) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa"] }),
    }),
  );
  connection.active_workspace_id = null;
});

it("waits for pending integration defaults before saving", async () => {
  connection.capabilities = ["agents", "integrations"];
  const catalogue = deferred<{ data: unknown }>();
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations") return catalogue.promise;
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Pending", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Pending" },
  });
  expect(await screen.findByText("Loading default integrations…")).toBeTruthy();
  expect(
    (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  catalogue.resolve({
    data: [
      {
        id: "exa",
        name: "Exa",
        endpoint: "https://api.exa.ai",
        skill_id: null,
        has_api_key: true,
        status: "ready",
      },
    ],
  });
  await waitFor(() =>
    expect((screen.getByLabelText(/Exa/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa"] }),
    }),
  );
});

it("keeps the draft and allows saving when integration defaults fail", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations") return Promise.reject(new Error("offline"));
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Fallback", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(
    await screen.findByText(/Integration defaults may be incomplete/),
  ).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Fallback" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ name: "Fallback", integration_ids: [] }),
    }),
  );
});

it("selects all Skills despite an active source filter", async () => {
  connection.capabilities = [
    "agents",
    "agent-scope",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
  ];
  connection.active_workspace_id = "w";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Global",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Global",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "built",
              name: "Built",
              description: "",
              origin: "built-in",
              scope_label: "Built-in",
              skill_ref: "/!/Built",
            },
            {
              id: "mine",
              name: "Mine",
              description: "",
              origin: "workspace",
              scope_id: "w",
              scope_label: "Team",
              skill_ref: "/w/Mine",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Bulk", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Bulk" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  const mine = (await screen.findByLabelText(/Mine/)) as HTMLInputElement;
  await waitFor(() => expect(mine.checked).toBe(true));
  fireEvent.click(mine);
  fireEvent.click(screen.getByRole("button", { name: "Built-in" }));
  expect(screen.queryByLabelText(/Mine/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Select all Skills" }));
  expect(
    screen
      .getByRole("button", { name: "Built-in" })
      .getAttribute("aria-pressed"),
  ).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  await waitFor(() =>
    expect((screen.getByLabelText(/Mine/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({
        skill_refs: ["/Global", "/!/Built", "/w/Mine"],
      }),
    }),
  );
  connection.active_workspace_id = null;
});

it("clears every Skill and keeps exclusions across scope changes", async () => {
  connection.capabilities = [
    "agents",
    "agent-scope",
    "skills",
    "skill-references",
    "disk-skills",
    "built-in-skills",
  ];
  connection.active_workspace_id = "w";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Global",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Global",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/disk-skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "built",
              name: "Built",
              description: "",
              origin: "built-in",
              scope_label: "Built-in",
              skill_ref: "/!/Built",
            },
            {
              id: "mine",
              name: "Mine",
              description: "",
              origin: "workspace",
              scope_id: "w",
              scope_label: "Team",
              skill_ref: "/w/Mine",
            },
          ],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Cleared", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Cleared" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  await waitFor(() =>
    expect((screen.getByLabelText(/Mine/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Built-in" }));
  fireEvent.click(screen.getByRole("button", { name: "Clear Skills" }));
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  for (const name of [/Global/, /Built/, /Mine/])
    expect((screen.getByLabelText(name) as HTMLInputElement).checked).toBe(
      false,
    );
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "global" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  for (const name of [/Global/, /Built/, /Mine/])
    expect((screen.getByLabelText(name) as HTMLInputElement).checked).toBe(
      false,
    );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_refs: [] }),
    }),
  );
  connection.active_workspace_id = null;
});

it("selects all Skills across pages while editing", async () => {
  connection.capabilities = ["agents", "skills", "skill-references"];
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? {
              items: [
                {
                  id: "two",
                  name: "Two",
                  description: "",
                  body: "",
                  project_label: null,
                  skill_ref: "/Two",
                },
              ],
              next_cursor: null,
            }
          : {
              items: [
                {
                  id: "one",
                  name: "One",
                  description: "",
                  body: "",
                  project_label: null,
                  skill_ref: "/One",
                },
              ],
              next_cursor: "next",
            },
      });
    if (path === "/agents")
      return Promise.resolve({
        data: {
          items: [agentFixture({ skill_refs: ["/One"] })],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({ skill_refs: ["/One", "/Two"] }),
  });
  renderAgents();
  await openEdit("First");
  await waitFor(() =>
    expect((screen.getByLabelText(/One/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  expect(screen.queryByLabelText(/Two/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Select all Skills" }));
  const two = (await screen.findByLabelText(/Two/)) as HTMLInputElement;
  await waitFor(() => expect(two.checked).toBe(true));
  expect((screen.getByLabelText(/One/) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { skill_refs: ["/One", "/Two"] } }),
    ),
  );
});

it("keeps the previous selection when Select all cannot load every page", async () => {
  connection.capabilities = ["agents", "skills", "skill-references"];
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return options?.params?.query?.cursor
        ? Promise.reject(new Error("offline"))
        : Promise.resolve({
            data: {
              items: [
                {
                  id: "one",
                  name: "One",
                  description: "",
                  body: "",
                  project_label: null,
                  skill_ref: "/One",
                },
              ],
              next_cursor: "next",
            },
          });
    if (path === "/agents")
      return Promise.resolve({
        data: {
          items: [agentFixture({ skill_refs: ["/One"] })],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  await openEdit("First");
  await waitFor(() =>
    expect((screen.getByLabelText(/One/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Select all Skills" }));
  expect(await screen.findByText(/Could not load every Skill/)).toBeTruthy();
  expect((screen.getByLabelText(/One/) as HTMLInputElement).checked).toBe(true);
  expect(mocks.patch).not.toHaveBeenCalled();
});

it("keeps a newer manual Skill change when Select all resolves late", async () => {
  connection.capabilities = ["agents", "skills", "skill-references"];
  const later = deferred<{ data: unknown }>();
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return options?.params?.query?.cursor
        ? later.promise
        : Promise.resolve({
            data: {
              items: [
                {
                  id: "one",
                  name: "One",
                  description: "",
                  body: "",
                  project_label: null,
                  skill_ref: "/One",
                },
              ],
              next_cursor: "next",
            },
          });
    if (path === "/agents")
      return Promise.resolve({
        data: {
          items: [agentFixture({ skill_refs: ["/One"] })],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({ skill_refs: ["/Two"] }),
  });
  renderAgents();
  await openEdit("First");
  await waitFor(() =>
    expect((screen.getByLabelText(/One/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Select all Skills" }));
  fireEvent.click(screen.getByLabelText(/One/));
  later.resolve({
    data: {
      items: [
        {
          id: "two",
          name: "Two",
          description: "",
          body: "",
          project_label: null,
          skill_ref: "/Two",
        },
      ],
      next_cursor: null,
    },
  });
  const two = (await screen.findByLabelText(/Two/)) as HTMLInputElement;
  await waitFor(() => expect(two.checked).toBe(true));
  expect((screen.getByLabelText(/One/) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { skill_refs: ["/Two"] } }),
    ),
  );
});

it("selects and clears integrations without changing Skills", async () => {
  connection.capabilities = [
    "agents",
    "skills",
    "skill-references",
    "integrations",
  ];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills")
      return Promise.resolve({
        data: {
          items: [
            {
              id: "managed",
              name: "Guide",
              description: "",
              body: "",
              project_label: null,
              skill_ref: "/Guide",
            },
          ],
          next_cursor: null,
        },
      });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
          {
            id: "tavily",
            name: "Tavily",
            endpoint: "https://api.tavily.com",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Bulk", max_steps: 100 }),
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Bulk" },
  });
  const exa = (await screen.findByLabelText(/Exa/)) as HTMLInputElement;
  const tavily = (await screen.findByLabelText(/Tavily/)) as HTMLInputElement;
  await waitFor(() => expect(exa.checked).toBe(true));
  await waitFor(() => expect(tavily.checked).toBe(true));
  fireEvent.click(tavily);
  fireEvent.click(screen.getByRole("button", { name: "Clear integrations" }));
  expect((screen.getByLabelText(/Exa/) as HTMLInputElement).checked).toBe(
    false,
  );
  expect((screen.getByLabelText(/Tavily/) as HTMLInputElement).checked).toBe(
    false,
  );
  expect((screen.getByLabelText(/Guide/) as HTMLInputElement).checked).toBe(
    true,
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Select all integrations" }),
  );
  await waitFor(() =>
    expect((screen.getByLabelText(/Exa/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  expect((screen.getByLabelText(/Tavily/) as HTMLInputElement).checked).toBe(
    true,
  );
  expect((screen.getByLabelText(/Guide/) as HTMLInputElement).checked).toBe(
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({
        integration_ids: ["exa", "tavily"],
        skill_refs: ["/Guide"],
      }),
    }),
  );
});

it("clears an unavailable saved integration on edit", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    if (path === "/agents")
      return Promise.resolve({
        data: {
          items: [agentFixture({ integration_ids: ["exa", "missing"] })],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({ integration_ids: [] }),
  });
  renderAgents();
  await openEdit("First");
  expect(await screen.findByLabelText(/missing/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Clear integrations" }));
  expect(screen.queryByLabelText(/missing/)).toBeNull();
  expect((screen.getByLabelText(/Exa/) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { integration_ids: [] } }),
    ),
  );
});

it("clears an unavailable saved Skill on edit", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills/{skill_id}")
      return Promise.resolve({
        data: undefined,
        error: { title: "Not found", code: "skill_not_found" },
        response: { status: 404 },
      });
    if (path === "/skills")
      return Promise.resolve({ data: { items: [], next_cursor: null } });
    if (path === "/agents")
      return Promise.resolve({
        data: {
          items: [agentFixture({ skill_ids: ["missing"] })],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.patch.mockResolvedValue({ data: agentFixture({ skill_ids: [] }) });
  renderAgents();
  await openEdit("First");
  const missing = (await screen.findByLabelText(/missing/)) as HTMLInputElement;
  await waitFor(() => expect(missing.checked).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Clear Skills" }));
  expect((screen.getByLabelText(/missing/) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { skill_ids: [] } }),
    ),
  );
});

it("selects all integrations while editing", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
          {
            id: "tavily",
            name: "Tavily",
            endpoint: "https://api.tavily.com",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    if (path === "/agents")
      return Promise.resolve({
        data: {
          items: [agentFixture({ integration_ids: ["exa"] })],
          next_cursor: null,
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({ integration_ids: ["exa", "tavily"] }),
  });
  renderAgents();
  await openEdit("First");
  const exa = (await screen.findByLabelText(/Exa/)) as HTMLInputElement;
  await waitFor(() => expect(exa.checked).toBe(true));
  expect((screen.getByLabelText(/Tavily/) as HTMLInputElement).checked).toBe(
    false,
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Select all integrations" }),
  );
  await waitFor(() =>
    expect((screen.getByLabelText(/Tavily/) as HTMLInputElement).checked).toBe(
      true,
    ),
  );
  expect((screen.getByLabelText(/Exa/) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { integration_ids: ["exa", "tavily"] } }),
    ),
  );
});

it("opens the edit form directly and Cancel clears the selection", async () => {
  renderAgents();
  await openEdit("First");
  expect(screen.getByLabelText("Name")).toBeTruthy();
  const save = screen.getByRole("button", { name: "Save" });
  const actions = save.closest(".final-actions") as HTMLElement;
  expect(
    within(actions)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Save", "Archive", "Cancel"]);
  expect(save.classList.contains("btn-primary")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(
    await screen.findByText(
      "Select an agent from the list to see its settings.",
    ),
  ).toBeTruthy();
  expect(screen.queryByLabelText("Name")).toBeNull();
});

it("shows unsaved changes until the edit is saved", async () => {
  let saved = agentFixture();
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : { data: { items: [saved], next_cursor: null } },
    ),
  );
  mocks.patch.mockImplementation((_path: string, options) => {
    saved = { ...saved, ...options.body };
    return Promise.resolve({ data: saved });
  });
  renderAgents();
  await openEdit("First");
  expect(screen.queryByText(/Unsaved changes/)).toBeNull();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Renamed" },
  });
  expect(await screen.findByText(/Unsaved changes/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByText(/Unsaved changes/)).toBeNull());
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Renamed",
  );
});

function renderAgents(initialSelectedId?: string) {
  function Harness() {
    const [selectedId, setSelectedId] = useState<string | undefined>(
      initialSelectedId,
    );
    return (
      <Agents
        connection={connection}
        onUnauthorized={() => {}}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onClearSelection={() => setSelectedId(undefined)}
      />
    );
  }
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false, gcTime: 0 } },
        })
      }
    >
      <Harness />
    </QueryClientProvider>,
  );
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((resolver) => {
    resolve = resolver;
  });
  return { promise, resolve };
}

function agentFixture(overrides: Record<string, unknown> = {}) {
  return {
    id: "a",
    name: "First",
    backend_id: "stub",
    model: null,
    system_prompt: "",
    max_steps: 8,
    archived: false,
    ...overrides,
  };
}

async function selectAgent(name: string) {
  const link = await screen.findByRole("link", { name: new RegExp(name) });
  fireEvent.click(link);
  await waitFor(() => expect(link.getAttribute("aria-current")).toBe("true"));
}

async function openEdit(name = "First") {
  await selectAgent(name);
  await screen.findByRole("heading", { level: 2, name: "Edit agent" });
}
beforeEach(() => {
  vi.clearAllMocks();
  connection.capabilities = ["agents"];
  connection.active_workspace_id = null;
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) =>
      Promise.resolve(
        path === "/info"
          ? { data: { capabilities: ["agents"] } }
          : path === "/backends"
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
  const activeAgent = screen.getByRole("link", { name: /First/ });
  expect(activeAgent.getAttribute("href")).toBe("#/agents/a");
  expect(
    activeAgent.querySelector(".backend-list-main")?.firstElementChild,
  ).toBe(activeAgent.querySelector(".status-dot-ok"));
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Second")).toBeTruthy();
  const archivedAgent = screen.getByRole("link", { name: /Second/ });
  expect(
    archivedAgent.querySelector(".backend-list-main")?.firstElementChild,
  ).toBe(archivedAgent.querySelector(".status-dot-unknown"));
  expect(document.querySelector(".agent-list-status")).toBeNull();
  await selectAgent("Second");
  expect(
    await screen.findByRole("heading", { level: 2, name: "Second" }),
  ).toBeTruthy();
  expect(screen.getByText("Archived", { selector: "p" })).toBeTruthy();
  expect(screen.queryByLabelText("Name")).toBeNull();
  expect(screen.queryByRole("button", { name: "Archive" })).toBeNull();
  await selectAgent("First");
  expect(
    await screen.findByRole("heading", { level: 2, name: "Edit agent" }),
  ).toBeTruthy();
  expect(screen.getByRole("button", { name: "Archive" })).toBeTruthy();
});

it("keeps the agent list compact", async () => {
  const id = "agent-0123456789abcdef0123456789abcdef";
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : {
            data: {
              items: [agentFixture({ id, name: "Reviewer" })],
              next_cursor: null,
            },
          },
    ),
  );
  renderAgents();
  expect(await screen.findByText("Reviewer")).toBeTruthy();
  expect(document.querySelector(".backend-list-id")).toBeNull();
  expect(document.querySelector(".agent-list-status")).toBeNull();
  expect(document.querySelector(".agent-list-meta")).toBeNull();
  expect(screen.queryByText("Searches the agents loaded so far.")).toBeNull();
});

it("shows a complete affected-chat summary only on the edit form", async () => {
  mocks.get.mockImplementation(
    (
      path: string,
      options?: { params?: { query?: { cursor?: string; agent_id?: string } } },
    ) => {
      if (path === "/backends")
        return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
      if (path === "/sessions") {
        expect(options?.params?.query?.agent_id).toBe("a");
        return Promise.resolve({
          data: {
            items: [
              {
                id: "recent",
                agent_id: "a",
                title: "Recent chat",
                updated_at: new Date().toISOString(),
              },
              {
                id: "untitled",
                agent_id: "a",
                title: "",
                updated_at: new Date().toISOString(),
              },
              {
                id: "older",
                agent_id: "a",
                title: "Hidden older title",
                updated_at: "2000-01-01T00:00:00Z",
              },
            ],
            next_cursor: null,
          },
        });
      }
      return Promise.resolve({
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
          next_cursor: null,
        },
      });
    },
  );
  renderAgents();
  await openEdit("First");
  const summary = await screen.findByRole("heading", {
    name: "Chats affected by these settings",
  });
  expect(
    summary.compareDocumentPosition(
      screen.getByRole("button", { name: "Save" }),
    ) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(await screen.findByText("Recent chat")).toBeTruthy();
  expect(await screen.findByText("Untitled")).toBeTruthy();
  expect(await screen.findByText("Earlier: 1 chat")).toBeTruthy();
  expect(screen.queryByText("Hidden older title")).toBeNull();
  expect(
    screen.getByText("Changes apply from each chat’s next turn."),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
  expect(
    screen.queryByRole("heading", { name: "Chats affected by these settings" }),
  ).toBeNull();
});

it("shows zero earlier chats when an agent has no sessions", async () => {
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [] } });
    if (path === "/sessions")
      return Promise.resolve({ data: { items: [], next_cursor: null } });
    return Promise.resolve({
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
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(await screen.findByText("Earlier: 0 chats")).toBeTruthy();
  expect(document.querySelector(".affected-chats ul")).toBeNull();
});

it("hides partial results on failure and retries the complete summary", async () => {
  let failed = false;
  mocks.patch.mockResolvedValue({
    data: { id: "a" },
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/sessions") {
      if (!failed) {
        failed = true;
        return Promise.reject(new Error("offline"));
      }
      return Promise.resolve({
        data: {
          items: [
            {
              id: "recent",
              agent_id: "a",
              title: "Recent",
              updated_at: new Date().toISOString(),
            },
          ],
          next_cursor: null,
        },
      });
    }
    return Promise.resolve({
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
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(
    await screen.findByText(/Affected chats are unavailable/),
  ).toBeTruthy();
  expect(screen.queryByText(/Earlier:/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Recent")).toBeTruthy();
  expect(await screen.findByText("Earlier: 0 chats")).toBeTruthy();
});

it("keeps valid settings saveable when the affected-chat request fails", async () => {
  mocks.patch.mockResolvedValue({
    data: agentFixture({ name: "Still editable" }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/sessions") return Promise.reject(new Error("offline"));
    return Promise.resolve({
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
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(
    await screen.findByText(/Affected chats are unavailable/),
  ).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Still editable" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { name: "Still editable" } }),
    ),
  );
});

it("does not show a late summary from the previously edited agent", async () => {
  let resolveFirst: ((value: unknown) => void) | undefined;
  mocks.get.mockImplementation(
    (
      path: string,
      options?: { params?: { query?: { agent_id?: string } } },
    ) => {
      if (path === "/backends")
        return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
      if (path === "/sessions" && options?.params?.query?.agent_id === "a")
        return new Promise((resolve) => {
          resolveFirst = resolve;
        });
      if (path === "/sessions")
        return Promise.resolve({
          data: {
            items: [
              {
                id: "b-chat",
                agent_id: "b",
                title: "Second agent chat",
                updated_at: new Date().toISOString(),
              },
            ],
            next_cursor: null,
          },
        });
      return Promise.resolve({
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
            {
              id: "b",
              name: "Second",
              backend_id: "stub",
              model: null,
              system_prompt: "",
              max_steps: 8,
              archived: false,
            },
          ],
          next_cursor: null,
        },
      });
    },
  );
  renderAgents();
  await selectAgent("First");
  expect(await screen.findByText("Loading affected chats…")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await selectAgent("Second");
  expect(await screen.findByText("Second agent chat")).toBeTruthy();
  resolveFirst?.({
    data: {
      items: [
        {
          id: "a-chat",
          agent_id: "a",
          title: "First agent chat",
          updated_at: new Date().toISOString(),
        },
      ],
      next_cursor: null,
    },
  });
  await waitFor(() =>
    expect(screen.queryByText("First agent chat")).toBeNull(),
  );
  expect(screen.getByText("Second agent chat")).toBeTruthy();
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

it("creates with the backend default, empty prompt, and 100 steps", async () => {
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  await screen.findByText("First");
  fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
  const backend = screen.getByLabelText("Backend", { exact: true });
  expect((backend as HTMLSelectElement).value).toBe("stub");
  expect(
    within(backend)
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual(["other", "stub"]);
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
      max_steps: 100,
    },
  });
});

it("opts new role-capable agents into server defaults with sparse settings", async () => {
  connection.capabilities = ["agents", "agent-roles"];
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/agent-defaults"
          ? {
              data: {
                version: "v1",
                workspace_id: null,
                values: {
                  skills: {},
                  integrations: {},
                  tools: {},
                  system_information: false,
                  delegation_max_active: 3,
                  delegation_max_depth: 2,
                },
                order: {
                  skills: [],
                  integrations: [],
                  delegation_executors: [],
                },
              },
            }
          : { data: { items: [], next_cursor: null } },
    ),
  );
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Sparse" }),
    response: { status: 201 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  await screen.findByText("Loading server defaults…");
  await waitFor(() =>
    expect(screen.queryByText("Loading server defaults…")).toBeNull(),
  );
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Sparse" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({
        settings: { role_id: null, overrides: {} },
      }),
    }),
  );
  expect(mocks.post.mock.calls[0][1].body).not.toHaveProperty("memory_tools");
  expect(mocks.post.mock.calls[0][1].body).not.toHaveProperty(
    "integration_ids",
  );
});

it("clears role membership without clearing the agent's saved overrides", async () => {
  connection.capabilities = ["agents", "agent-roles"];
  const saved = agentFixture({ id: "role-agent", name: "Role user" });
  const assigned = {
    ...saved,
    settings: {
      role_id: "r1",
      role_name: "Reviewer",
      defaults: {
        version: "v1",
        workspace_id: null,
        values: {},
        order: { skills: [], integrations: [], delegation_executors: [] },
      },
      role_values: {},
      role_overrides: {},
      overrides: { tools: { memory_search: false } },
      effective: { tools: { memory_search: false } },
      order: { skills: [], integrations: [], delegation_executors: [] },
    },
  };
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/roles"
          ? {
              data: {
                items: [{ id: "r1", name: "Reviewer", archived: false }],
                next_cursor: null,
              },
            }
          : { data: { items: [assigned], next_cursor: null } },
    ),
  );
  mocks.patch.mockResolvedValue({
    data: {
      ...assigned,
      settings: { ...assigned.settings, role_id: null, role_name: null },
    },
  });
  renderAgents();
  await openEdit("Role user");
  fireEvent.change(screen.getByLabelText("Role"), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Save role assignment" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { settings: { role_id: null } } }),
    ),
  );
});

it("creates workspace agents, reopens their scope, and clears scope with null", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = "workspace-a";
  mocks.post.mockResolvedValue({
    data: agentFixture({
      id: "new",
      name: "Scoped",
      max_steps: 100,
      workspace_id: "workspace-a",
    }),
    response: { status: 201 },
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Scoped", max_steps: 100 }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/agents/{agent_id}"
          ? {
              data: agentFixture({
                id: "new",
                name: "Scoped",
                max_steps: 100,
                workspace_id: "workspace-a",
              }),
            }
          : {
              data: {
                items: [
                  {
                    id: "a",
                    name: "Bound",
                    backend_id: "stub",
                    model: null,
                    system_prompt: "",
                    max_steps: 8,
                    archived: false,
                    workspace_id: "workspace-a",
                  },
                ],
                next_cursor: null,
              },
            },
    ),
  );
  renderAgents();
  await screen.findByText("Bound");
  fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Scoped" },
  });
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: {
        name: "Scoped",
        backend_id: "stub",
        model: null,
        system_prompt: "",
        max_steps: 100,
        workspace_id: "workspace-a",
      },
    }),
  );
  expect(
    ((await screen.findByLabelText("Availability")) as HTMLSelectElement).value,
  ).toBe("workspace");
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "global" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { workspace_id: null } }),
    ),
  );
});

it("keeps global scope control available without a workspace and omits it on older servers", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = null;
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(
    (screen.getByRole("option", { name: "Workspace" }) as HTMLOptionElement)
      .disabled,
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  cleanup();
  connection.capabilities = ["agents"];
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(screen.queryByLabelText("Availability")).toBeNull();
});

it("creates an Agent with Skill selections kept in selection order across pages", async () => {
  connection.capabilities = ["agents", "skills", "catalog-name-sort"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation(
    (path: string, options?: { params?: { query?: { cursor?: string } } }) => {
      if (path === "/backends")
        return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
      if (path === "/skills")
        return Promise.resolve(
          options?.params?.query?.cursor
            ? {
                data: {
                  items: [
                    {
                      id: "s2",
                      name: "Alpha skill",
                      description: "Two",
                      body: "",
                      project_label: null,
                    },
                  ],
                  next_cursor: null,
                },
              }
            : {
                data: {
                  items: [
                    {
                      id: "s1",
                      name: "Zebra skill",
                      description: "One",
                      body: "",
                      project_label: null,
                    },
                  ],
                  next_cursor: "next",
                },
              },
        );
      return Promise.resolve({ data: { items: [], next_cursor: null } });
    },
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Skilled" },
  });
  expect(
    (await screen.findByLabelText(/Zebra skill/)) as HTMLInputElement,
  ).toBeTruthy();
  expect(
    (await screen.findByLabelText(/Alpha skill/)) as HTMLInputElement,
  ).toBeTruthy();
  expect(
    (screen.getByLabelText(/Zebra skill/) as HTMLInputElement).checked,
  ).toBe(true);
  expect(
    (screen.getByLabelText(/Alpha skill/) as HTMLInputElement).checked,
  ).toBe(true);
  const skillNames = screen
    .getAllByRole("checkbox")
    .map((checkbox) => checkbox.parentElement?.textContent ?? "");
  expect(
    skillNames.findIndex((label) => label.includes("Alpha skill")),
  ).toBeLessThan(
    skillNames.findIndex((label) => label.includes("Zebra skill")),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ skill_ids: ["s1", "s2"] }),
    }),
  );
});

it("creates an Agent with ordered integrations and shows configuration status", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/integrations"
          ? {
              data: [
                {
                  id: "exa",
                  name: "Exa",
                  endpoint: "https://api.exa.ai",
                  skill_id: null,
                  has_api_key: true,
                  status: "ready",
                },
                {
                  id: "other",
                  name: "Other",
                  endpoint: "https://other.example",
                  skill_id: null,
                  has_api_key: false,
                  status: "needs_api_key",
                },
              ],
            }
          : { data: { items: [], next_cursor: null } },
    ),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Researcher" },
  });
  const exa = (await screen.findByLabelText(/Exa/)) as HTMLInputElement;
  const other = (await screen.findByLabelText(/Other/)) as HTMLInputElement;
  expect(exa.checked).toBe(true);
  expect(other.checked).toBe(true);
  expect(screen.getByText("needs_api_key")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa", "other"] }),
    }),
  );
});

it("edits an existing unavailable integration selection without losing status", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      id: "agent",
      name: "Researcher",
      max_steps: 10,
      integration_ids: ["exa", "other"],
    }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/integrations"
          ? {
              data: [
                {
                  id: "exa",
                  name: "Exa",
                  endpoint: "https://api.exa.ai",
                  skill_id: null,
                  has_api_key: true,
                  status: "credential_unavailable",
                },
                {
                  id: "other",
                  name: "Other",
                  endpoint: "https://other.example",
                  skill_id: null,
                  has_api_key: true,
                  status: "ready",
                },
              ],
            }
          : {
              data: {
                items: [
                  {
                    id: "agent",
                    name: "Researcher",
                    backend_id: "stub",
                    model: null,
                    system_prompt: "",
                    max_steps: 10,
                    archived: false,
                    integration_ids: ["exa"],
                  },
                ],
                next_cursor: null,
              },
            },
    ),
  );
  renderAgents();
  await openEdit("Researcher");
  const unavailable = await screen.findByLabelText<HTMLInputElement>(/Exa/);
  expect(unavailable.checked).toBe(true);
  expect(screen.getByText("credential_unavailable")).toBeTruthy();
  fireEvent.click(await screen.findByLabelText(/Other/));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { integration_ids: ["exa", "other"] } }),
    ),
  );
});

it("selects both catalog providers for an Agent", async () => {
  connection.capabilities = ["agents", "integrations"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/integrations"
          ? {
              data: [
                {
                  id: "exa",
                  name: "Exa",
                  endpoint: "https://api.exa.ai",
                  skill_id: null,
                  has_api_key: true,
                  status: "ready",
                },
                {
                  id: "tavily",
                  name: "Tavily",
                  endpoint: "https://api.tavily.com",
                  skill_id: "tavily-skill",
                  has_api_key: true,
                  status: "ready",
                },
              ],
            }
          : { data: { items: [], next_cursor: null } },
    ),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Researcher" },
  });
  const exa = (await screen.findByLabelText(/Exa/)) as HTMLInputElement;
  const tavily = (await screen.findByLabelText(/Tavily/)) as HTMLInputElement;
  expect(exa.checked).toBe(true);
  expect(tavily.checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa", "tavily"] }),
    }),
  );
});

it("omits integration controls and requests on servers without the capability", async () => {
  connection.capabilities = ["agents"];
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(screen.queryByText("Integrations", { selector: "legend" })).toBeNull();
  expect(mocks.get.mock.calls.some(([path]) => path === "/integrations")).toBe(
    false,
  );
});

it("creates and clears selected memory tools only when the capability is advertised", async () => {
  connection.capabilities = [
    "agents",
    "agent-memory-tools",
    "memory-permissions-v2",
  ];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : { data: { items: [], next_cursor: null } },
    ),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Memory agent" },
  });
  for (const label of [
    "List, search and read memory",
    "Add memory entry",
    "Update memory entry",
    "Delete memory entry",
  ])
    expect(
      ((await screen.findByLabelText(label)) as HTMLInputElement).checked,
    ).toBe(true);
  fireEvent.click(await screen.findByLabelText("Delete memory entry"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      baseUrl: connection.baseUrl.replace(/\/v1$/, "/v2"),
      body: expect.objectContaining({
        memory_tools: ["memory_read", "memory_add", "memory_update"],
      }),
    }),
  );

  mocks.post.mockClear();
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      id: "agent",
      name: "Memory agent",
      max_steps: 10,
      memory_tools: [],
    }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : {
            data: {
              items: [
                {
                  id: "agent",
                  name: "Memory agent",
                  backend_id: "stub",
                  model: null,
                  system_prompt: "",
                  max_steps: 10,
                  archived: false,
                  memory_tools: ["memory_read"],
                },
              ],
              next_cursor: null,
            },
          },
    ),
  );
  cleanup();
  renderAgents();
  await openEdit("Memory agent");
  const read = await screen.findByLabelText<HTMLInputElement>(
    "List, search and read memory",
  );
  expect(read.checked).toBe(true);
  fireEvent.click(read);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        baseUrl: connection.baseUrl.replace(/\/v1$/, "/v2"),
        body: { memory_tools: [] },
      }),
    ),
  );
});

it("resolves a saved Skill outside loaded pages and sends an explicit empty array when detached", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.patch.mockResolvedValue({
    data: agentFixture({ skill_ids: [] }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/skills/{skill_id}"
          ? {
              data: {
                id: "saved",
                name: "Saved skill",
                description: "Outside page",
                body: "",
                project_label: null,
              },
            }
          : path === "/skills"
            ? { data: { items: [], next_cursor: null } }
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
                      skill_ids: ["saved"],
                    },
                  ],
                  next_cursor: null,
                },
              },
    ),
  );
  renderAgents();
  await openEdit("First");
  const saved = await screen.findByLabelText(/Saved skill/);
  expect((saved as HTMLInputElement).checked).toBe(true);
  fireEvent.click(saved);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { skill_ids: [] } }),
    ),
  );
});

it("keeps unrelated edits saveable when the Skill catalogue fails", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.patch.mockResolvedValue({
    data: agentFixture({ name: "Still editable", skill_ids: ["saved"] }),
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/skills") return Promise.reject(new Error("offline"));
    return Promise.resolve({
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
            skill_ids: ["saved"],
          },
        ],
        next_cursor: null,
      },
    });
  });
  renderAgents();
  await openEdit("First");
  expect(await screen.findByText(/Could not load Skills/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Still editable" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({ body: { name: "Still editable" } }),
    ),
  );
});

it("retains a missing attachment until the user explicitly removes it", async () => {
  connection.capabilities = ["agents", "skills"];
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : path === "/skills/{skill_id}"
          ? {
              data: undefined,
              error: { title: "Not found", code: "skill_not_found" },
              response: { status: 404 },
            }
          : path === "/skills"
            ? { data: { items: [], next_cursor: null } }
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
                      skill_ids: ["missing"],
                    },
                  ],
                  next_cursor: null,
                },
              },
    ),
  );
  renderAgents();
  await openEdit("First");
  expect(
    await screen.findByText(/Selected Skill “missing” could not be loaded/),
  ).toBeTruthy();
  expect(
    (await screen.findByLabelText(/missing/)) as HTMLInputElement,
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Remove selection" }));
  await waitFor(() => expect(screen.queryByLabelText("missing")).toBeNull());
});

it("creates an Agent with the exact selected catalog identifier", async () => {
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({
        data: { capabilities: ["agents", "backend-model-catalog"] },
      });
    if (path === "/backends")
      return Promise.resolve({
        data: {
          backends: [
            { id: "ollama", kind: "ollama", supports_model_catalog: true },
          ],
        },
      });
    if (path === "/backends/{backend_id}/models")
      return Promise.resolve({
        data: {
          models: [
            { id: "org/model10" },
            { id: "org/model:Q4_K_M" },
            { id: "org/model2" },
          ],
        },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Catalog agent" },
  });
  await screen.findByRole("option", { name: "org/model:Q4_K_M" });
  expect(
    within(screen.getByLabelText("Model"))
      .getAllByRole("option")
      .slice(1)
      .map((option) => option.textContent),
  ).toEqual(["org/model:Q4_K_M", "org/model2", "org/model10"]);
  fireEvent.change(screen.getByLabelText("Model"), {
    target: { value: "org/model:Q4_K_M" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: {
        name: "Catalog agent",
        backend_id: "ollama",
        model: "org/model:Q4_K_M",
        system_prompt: "",
        max_steps: 100,
      },
    }),
  );
});

it("accepts llama.cpp model IDs and suggests IDs from every agent page", async () => {
  mocks.post.mockResolvedValue({
    data: agentFixture({
      id: "new",
      name: "Local model agent",
      backend_id: "llamacpp-local",
      model: "new-org/new-model",
      max_steps: 100,
    }),
    response: { status: 201 },
  });
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({
        data: {
          backends: [
            { id: "llamacpp-local", kind: "llamacpp", model: "default/model" },
          ],
        },
      });
    if (path === "/agents")
      return Promise.resolve({
        data: options?.params?.query?.cursor
          ? {
              items: [
                agentFixture({
                  id: "older",
                  backend_id: "llamacpp-local",
                  model: "older/model",
                }),
              ],
              next_cursor: null,
            }
          : {
              items: [
                agentFixture({
                  id: "same-backend",
                  backend_id: "llamacpp-local",
                  model: "saved/model",
                }),
                agentFixture({
                  id: "other-backend",
                  backend_id: "other",
                  model: "wrong/model",
                }),
              ],
              next_cursor: "older-page",
            },
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Local model agent" },
  });
  const modelInput = await screen.findByLabelText("Model");
  expect(modelInput.tagName).toBe("INPUT");
  const suggestions = document.getElementById("agent-model-suggestions");
  await waitFor(() =>
    expect(suggestions?.querySelectorAll("option").length).toBe(3),
  );
  expect(
    Array.from(suggestions?.querySelectorAll("option") ?? []).map((option) =>
      option.getAttribute("value"),
    ),
  ).toEqual(["default/model", "older/model", "saved/model"]);
  fireEvent.change(modelInput, { target: { value: "new-org/new-model" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: {
        name: "Local model agent",
        backend_id: "llamacpp-local",
        model: "new-org/new-model",
        system_prompt: "",
        max_steps: 100,
      },
    }),
  );
  expect(screen.queryByDisplayValue("wrong/model")).toBeNull();
});

it("edits a llama.cpp agent with an exact user-entered model ID", async () => {
  const existing = agentFixture({
    id: "local-agent",
    name: "Local agent",
    backend_id: "llamacpp-local",
    model: "old/model",
  });
  mocks.patch.mockResolvedValue({
    data: { ...existing, model: "new/model" },
    response: { status: 200 },
  });
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({
        data: { backends: [{ id: "llamacpp-local", kind: "llamacpp" }] },
      });
    if (path === "/agents")
      return Promise.resolve({
        data: { items: [existing], next_cursor: null },
      });
    if (path === "/agents/{agent_id}")
      return Promise.resolve({ data: existing });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  await openEdit("Local agent");
  const modelInput = screen.getByLabelText("Model");
  expect(modelInput.tagName).toBe("INPUT");
  fireEvent.change(modelInput, { target: { value: "new/model" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        params: { path: { agent_id: "local-agent" } },
        body: { model: "new/model" },
      }),
    ),
  );
});

it("requires a new choice when a refreshed catalog removes the selected model", async () => {
  let refreshes = 0;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/info")
      return Promise.resolve({
        data: { capabilities: ["agents", "backend-model-catalog"] },
      });
    if (path === "/backends")
      return Promise.resolve({
        data: {
          backends: [
            { id: "ollama", kind: "ollama", supports_model_catalog: true },
          ],
        },
      });
    if (path === "/backends/{backend_id}/models") {
      refreshes += 1;
      return Promise.resolve({
        data: {
          models: refreshes === 1 ? [{ id: "model-a" }] : [{ id: "model-b" }],
        },
      });
    }
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Catalog agent" },
  });
  await screen.findByRole("option", { name: "model-a" });
  fireEvent.change(screen.getByLabelText("Model"), {
    target: { value: "model-a" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(
    /saved model is no longer listed/i,
  );
  expect(
    (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(mocks.post).not.toHaveBeenCalled();
});

it("sends changed edit fields as merge patch and archives after confirmation", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = "workspace-a";
  let listed = agentFixture({ workspace_id: "workspace-a" });
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : { data: { items: [listed], next_cursor: null } },
    ),
  );
  mocks.patch.mockImplementation((_path: string, options) => {
    listed = { ...listed, ...options.body };
    return Promise.resolve({ data: listed, response: { status: 200 } });
  });
  mocks.post.mockImplementation(() => {
    listed = { ...listed, archived: true };
    return Promise.resolve({ data: listed, response: { status: 200 } });
  });
  renderAgents();
  await openEdit("First");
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
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Renamed",
  );
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  expect(await screen.findByRole("dialog")).toBeTruthy();
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", {
      name: "Archive",
    }),
  );
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents/{agent_id}/archive", {
      params: { path: { agent_id: "a" } },
    }),
  );
  expect(
    await screen.findByRole("heading", { level: 2, name: "Renamed" }),
  ).toBeTruthy();
  expect(await screen.findByText("Archived", { selector: "p" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Archive" })).toBeNull();
});

it("clears an old explicit model when the backend changes", async () => {
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      backend_id: "other",
      model: null,
      system_prompt: "prompt",
    }),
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
  await openEdit("First");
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
  await selectAgent("First");
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }),
  );
  expect(mocks.post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Archive" }),
  );
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByLabelText("Name")).toBeTruthy();
});

it("offers the system information opt-in only when the capability is advertised", async () => {
  connection.capabilities = ["agents", "agent-system-information"];
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  mocks.patch.mockResolvedValue({
    data: agentFixture({
      id: "agent",
      name: "System agent",
      max_steps: 10,
      system_information_enabled: false,
    }),
    response: { status: 200 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "System agent" },
  });
  const toggle = await screen.findByLabelText<HTMLInputElement>(
    /Read-only system inspection/,
  );
  expect(toggle.checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ system_information_enabled: true }),
    }),
  );

  mocks.post.mockClear();
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path === "/backends"
        ? { data: { backends: [{ id: "stub" }] } }
        : {
            data: {
              items: [
                {
                  id: "agent",
                  name: "System agent",
                  backend_id: "stub",
                  model: null,
                  system_prompt: "",
                  max_steps: 10,
                  archived: false,
                  system_information_enabled: true,
                },
              ],
              next_cursor: null,
            },
          },
    ),
  );
  cleanup();
  renderAgents();
  await openEdit("System agent");
  const saved = await screen.findByLabelText<HTMLInputElement>(
    /Read-only system inspection/,
  );
  expect(saved.checked).toBe(true);
  fireEvent.click(saved);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        body: { system_information_enabled: false },
      }),
    ),
  );
});

it("omits the system information control and field without the capability", async () => {
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Created", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  expect(screen.queryByLabelText(/Read-only system inspection/)).toBeNull();
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Plain agent" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.post).toHaveBeenCalled());
  expect(mocks.post.mock.calls[0][1].body).not.toHaveProperty(
    "system_information_enabled",
  );
});

it("distinguishes loading and an empty catalog", async () => {
  let resolveAgents: ((value: unknown) => void) | undefined;
  mocks.get.mockImplementation((path: string) =>
    path === "/backends"
      ? Promise.resolve({ data: { backends: [{ id: "stub" }] } })
      : new Promise((resolve) => {
          resolveAgents = resolve;
        }),
  );
  renderAgents();
  expect(screen.getByText("Loading agents…")).toBeTruthy();
  resolveAgents?.({ data: { items: [], next_cursor: null } });
  expect(await screen.findByText("No agents yet.")).toBeTruthy();
  expect(
    screen.queryByText("Select an agent from the list to see its settings."),
  ).toBeNull();
});

it("filters loaded agents, preserves the selection, and reveals later matches", async () => {
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    return Promise.resolve({
      data: options?.params?.query?.cursor
        ? {
            items: [agentFixture({ id: "b", name: "Second" })],
            next_cursor: null,
          }
        : {
            items: [agentFixture({ id: "a", name: "First" })],
            next_cursor: "next",
          },
    });
  });
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  const filter = screen.getByLabelText("Filter agents");
  fireEvent.change(filter, { target: { value: "second" } });
  expect(screen.getByText(/No loaded agents match the filter/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  const second = await screen.findByRole("link", { name: /Second/ });
  fireEvent.click(second);
  expect(
    await screen.findByRole("heading", { level: 2, name: "Edit agent" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Second",
  );
  expect(second.getAttribute("aria-current")).toBe("true");
  fireEvent.change(filter, { target: { value: "first" } });
  expect(screen.queryByRole("link", { name: /Second/ })).toBeNull();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Second",
  );
  fireEvent.change(filter, { target: { value: "" } });
  expect(
    (await screen.findByRole("link", { name: /Second/ })).getAttribute(
      "aria-current",
    ),
  ).toBe("true");
});

it("resolves a linked agent beyond the loaded pages", async () => {
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}")
      return Promise.resolve({
        data: agentFixture({ id: "b", name: "Second", backend_id: "other" }),
      });
    return Promise.resolve({
      data: options?.params?.query?.cursor
        ? {
            items: [agentFixture({ id: "b", name: "Second" })],
            next_cursor: null,
          }
        : {
            items: [agentFixture({ id: "a", name: "First" })],
            next_cursor: "next",
          },
    });
  });
  renderAgents("b");
  expect(
    await screen.findByRole("heading", { level: 2, name: "Edit agent" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Second",
  );
  expect(screen.queryByRole("link", { name: /Second/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(
    (await screen.findByRole("link", { name: /Second/ })).getAttribute(
      "aria-current",
    ),
  ).toBe("true");
});

it("keeps the list usable when the selected agent is missing", async () => {
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}")
      return Promise.resolve({
        data: undefined,
        error: { title: "Not found", code: "agent_not_found" },
        response: { status: 404 },
      });
    return Promise.resolve({
      data: {
        items: [agentFixture({ id: "a", name: "First" })],
        next_cursor: null,
      },
    });
  });
  renderAgents("missing");
  expect(await screen.findByText("Agent not found")).toBeTruthy();
  expect(screen.getByRole("link", { name: /First/ })).toBeTruthy();
});

it("retries a failed agent detail read", async () => {
  let failed = false;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}") {
      if (!failed) {
        failed = true;
        return Promise.reject(new Error("offline"));
      }
      return Promise.resolve({
        data: agentFixture({ id: "b", name: "Recovered" }),
      });
    }
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents("b");
  expect(await screen.findByText(/Could not load the agent/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(
    await screen.findByRole("heading", { level: 2, name: "Edit agent" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Recovered",
  );
});

it("hides an ineligible detail and shows it after a workspace change", async () => {
  connection.capabilities = ["agents", "agent-scope"];
  connection.active_workspace_id = "w1";
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agents/{agent_id}")
      return Promise.resolve({
        data: agentFixture({
          id: "b",
          name: "Elsewhere",
          workspace_id: "w2",
        }),
      });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  renderAgents("b");
  expect(await screen.findByText("Agent unavailable")).toBeTruthy();
  expect(screen.queryByLabelText("Name")).toBeNull();
  cleanup();
  connection.active_workspace_id = "w2";
  renderAgents("b");
  expect(
    await screen.findByRole("heading", { level: 2, name: "Edit agent" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Elsewhere",
  );
});

it("deduplicates an agent that appears on two loaded pages", async () => {
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    return Promise.resolve({
      data: options?.params?.query?.cursor
        ? {
            items: [
              agentFixture({ id: "a", name: "Renamed" }),
              agentFixture({ id: "b", name: "Second" }),
            ],
            next_cursor: null,
          }
        : {
            items: [agentFixture({ id: "a", name: "First" })],
            next_cursor: "next",
          },
    });
  });
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText("Renamed")).toBeTruthy();
  expect(screen.getAllByRole("link", { name: /Renamed/ })).toHaveLength(1);
  expect(screen.queryByText("First")).toBeNull();
  expect(screen.getByRole("link", { name: /Second/ })).toBeTruthy();
});

it("keeps loaded rows and retries after a later page fails", async () => {
  let failed = false;
  mocks.get.mockImplementation((path: string, options) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (!options?.params?.query?.cursor)
      return Promise.resolve({
        data: {
          items: [agentFixture({ id: "a", name: "First" })],
          next_cursor: "next",
        },
      });
    if (!failed) {
      failed = true;
      return Promise.reject(new Error("offline"));
    }
    return Promise.resolve({
      data: {
        items: [agentFixture({ id: "b", name: "Second" })],
        next_cursor: null,
      },
    });
  });
  renderAgents();
  expect(await screen.findByText("First")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByText(/Could not load agents/)).toBeTruthy();
  expect(screen.getByText("First")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Second")).toBeTruthy();
});

it("keeps a failed save draft in the detail pane", async () => {
  mocks.patch.mockResolvedValue({
    data: undefined,
    error: { title: "Name conflict", code: "agent_name_conflict" },
    response: { status: 409 },
  });
  renderAgents();
  await openEdit("First");
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Draft name" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Name conflict")).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Draft name",
  );
});

it("reconciles a created agent with the detail and loaded list", async () => {
  let listed = [agentFixture()];
  mocks.post.mockImplementation(() => {
    const saved = agentFixture({ id: "new", name: "Created", max_steps: 100 });
    listed = [...listed, saved];
    return Promise.resolve({ data: saved, response: { status: 201 } });
  });
  mocks.get.mockImplementation((path: string) =>
    path === "/backends"
      ? Promise.resolve({ data: { backends: [{ id: "stub" }] } })
      : path === "/agents/{agent_id}"
        ? Promise.resolve({
            data: agentFixture({
              id: "new",
              name: "Created",
              max_steps: 100,
            }),
          })
        : Promise.resolve({
            data: { items: listed, next_cursor: null },
          }),
  );
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Created" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(
    await screen.findByRole("heading", { level: 2, name: "Edit agent" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
    "Created",
  );
  expect(
    (await screen.findByRole("link", { name: /Created/ })).getAttribute(
      "aria-current",
    ),
  ).toBe("true");
});

it("lists MCP connections with native defaults and selects them explicitly", async () => {
  connection.capabilities = ["agents", "integrations", "mcp-integrations"];
  const mcp = {
    id: "cad",
    name: "CAD server",
    idle_timeout_seconds: 900,
    call_timeout_seconds: 330,
    skill_id: null,
    skill_body: null,
    transport: { type: "stdio", command: "/cad", args: [] },
    revision: 1,
    status: "ready",
    diagnostic: null,
    discovered_at: null,
  };
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    if (path === "/mcp-integrations") return Promise.resolve({ data: [mcp] });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Catalog agent", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Catalog agent" },
  });
  const exa = (await screen.findByLabelText(/Exa/)) as HTMLInputElement;
  const cad = (await screen.findByLabelText(/CAD server/)) as HTMLInputElement;
  await waitFor(() => expect(exa.checked).toBe(true));
  expect(cad.checked).toBe(false);
  expect(screen.getByText("MCP · ready")).toBeTruthy();
  fireEvent.click(cad);
  expect(cad.checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa", "cad"] }),
    }),
  );
});

it("bulk selects and clears MCP connections and preserves manual choices on scope change", async () => {
  connection.capabilities = [
    "agents",
    "agent-scope",
    "integrations",
    "mcp-integrations",
  ];
  connection.active_workspace_id = "w1";
  const mcp = {
    id: "cad",
    name: "CAD server",
    idle_timeout_seconds: 900,
    call_timeout_seconds: 330,
    skill_id: null,
    skill_body: null,
    transport: { type: "stdio", command: "/cad", args: [] },
    revision: 1,
    status: "ready",
    diagnostic: null,
    discovered_at: null,
  };
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    if (path === "/mcp-integrations") return Promise.resolve({ data: [mcp] });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Bulk MCP", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Bulk MCP" },
  });
  const exa = (await screen.findByLabelText(/Exa/)) as HTMLInputElement;
  const cad = (await screen.findByLabelText(/CAD server/)) as HTMLInputElement;
  await waitFor(() => expect(exa.checked).toBe(true));
  expect(cad.checked).toBe(false);
  fireEvent.click(
    screen.getByRole("button", { name: "Select all integrations" }),
  );
  await waitFor(() => expect(cad.checked).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Clear integrations" }));
  expect(exa.checked).toBe(false);
  expect(cad.checked).toBe(false);
  fireEvent.click(cad);
  fireEvent.change(screen.getByLabelText("Availability"), {
    target: { value: "workspace" },
  });
  await waitFor(() => expect(cad.checked).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["cad"] }),
    }),
  );
  connection.active_workspace_id = null;
});

it("inherits role MCP grants on create and lets an agent exclude them", async () => {
  connection.capabilities = [
    "agents",
    "agent-roles",
    "integrations",
    "mcp-integrations",
  ];
  const role = {
    id: "role-cad",
    name: "CAD role",
    archived: false,
    defaults: {
      values: { integrations: { exa: true, cad: true } },
    },
    effective: {
      integrations: { exa: true, cad: true },
      skills: {},
      tools: {},
      system_information: false,
      delegation_max_active: 3,
      delegation_max_depth: 2,
    },
    overrides: {},
    order: {
      skills: [],
      integrations: ["exa", "cad"],
      delegation_executors: [],
    },
  };
  const mcp = {
    id: "cad",
    name: "CAD server",
    idle_timeout_seconds: 900,
    call_timeout_seconds: 330,
    skill_id: null,
    skill_body: null,
    transport: { type: "stdio", command: "/cad", args: [] },
    revision: 1,
    status: "ready",
    diagnostic: null,
    discovered_at: null,
  };
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/agent-defaults")
      return Promise.resolve({
        data: {
          version: "v1",
          workspace_id: null,
          values: {
            skills: {},
            integrations: { exa: true, cad: false },
            tools: {},
            system_information: false,
            delegation_max_active: 3,
            delegation_max_depth: 2,
          },
          order: {
            skills: [],
            integrations: ["exa"],
            delegation_executors: [],
          },
        },
      });
    if (path === "/roles")
      return Promise.resolve({ data: { items: [role], next_cursor: null } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    if (path === "/mcp-integrations") return Promise.resolve({ data: [mcp] });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Role MCP", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Role MCP" },
  });
  const cad = (await screen.findByLabelText(/CAD server/)) as HTMLInputElement;
  await waitFor(() => expect(cad.checked).toBe(false));
  fireEvent.change(screen.getByLabelText("Role"), {
    target: { value: "role-cad" },
  });
  await waitFor(() => expect(cad.checked).toBe(true));
  fireEvent.click(cad);
  expect(cad.checked).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({
        settings: {
          role_id: "role-cad",
          overrides: { integrations: { cad: false } },
        },
      }),
    }),
  );
});

it("keeps layered MCP selections when saving other agent fields", async () => {
  connection.capabilities = [
    "agents",
    "agent-roles",
    "integrations",
    "mcp-integrations",
  ];
  const mcp = {
    id: "blender",
    name: "Blender",
    idle_timeout_seconds: 900,
    call_timeout_seconds: 330,
    skill_id: null,
    skill_body: null,
    transport: { type: "stdio", command: "/blender", args: [] },
    revision: 1,
    status: "ready",
    diagnostic: null,
    discovered_at: null,
  };
  const layeredSettings = {
    role_id: null,
    role_name: null,
    defaults: {
      version: "v1",
      workspace_id: null,
      values: {
        skills: {},
        integrations: { conformance: true, blender: false },
        tools: {},
        system_information: false,
        change_plans: false,
        memory_save_on_events: true,
        delegation_max_active: 3,
        delegation_max_depth: 2,
        access_scope: "everywhere",
      },
      order: {
        skills: [],
        integrations: ["conformance"],
        delegation_executors: [],
      },
    },
    role_overrides: null,
    role_values: null,
    overrides: {},
    effective: {
      skills: {},
      integrations: { conformance: true, blender: false },
      tools: {},
      system_information: false,
      change_plans: false,
      memory_save_on_events: true,
      delegation_max_active: 3,
      delegation_max_depth: 2,
      access_scope: "everywhere",
    },
    order: {
      skills: [],
      integrations: ["conformance"],
      delegation_executors: [],
    },
  };
  const agent = {
    ...agentFixture(),
    integration_ids: ["conformance"],
    memory_tools: [],
    skill_ids: [],
    skill_refs: [],
    settings: layeredSettings,
  };
  const blended = {
    ...agent,
    integration_ids: ["conformance", "blender"],
    settings: {
      ...layeredSettings,
      overrides: { integrations: { blender: true } },
      effective: {
        ...layeredSettings.effective,
        integrations: { conformance: true, blender: true },
      },
    },
  };
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({
        data: { backends: [{ id: "stub", model: "tiny" }] },
      });
    if (path === "/agents")
      return Promise.resolve({ data: { items: [agent], next_cursor: null } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "conformance",
            name: "Conformance integration",
            endpoint: "https://integration.example",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    if (path === "/mcp-integrations") return Promise.resolve({ data: [mcp] });
    return Promise.resolve({
      data: { items: [], next_cursor: null },
    });
  });
  mocks.patch
    .mockResolvedValueOnce({ data: blended, response: { status: 200 } })
    .mockResolvedValueOnce({
      data: { ...blended, name: "Renamed" },
      response: { status: 200 },
    });
  renderAgents();
  await openEdit();
  const blender = await screen.findByRole("switch", {
    name: "Blender Agent value",
  });
  fireEvent.click(blender);
  await waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual(
    expect.objectContaining({
      body: { settings: { overrides: { integrations: { blender: true } } } },
    }),
  );
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Renamed" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(2));
  expect(mocks.patch.mock.calls[1][1]).toEqual(
    expect.objectContaining({ body: { name: "Renamed" } }),
  );
  connection.active_workspace_id = null;
});

it("pins an explicitly disabled integration even when it matches the parent until reset", async () => {
  connection.capabilities = [
    "agents",
    "agent-roles",
    "integrations",
    "mcp-integrations",
  ];
  const mcp = {
    id: "blender",
    name: "Blender",
    idle_timeout_seconds: 900,
    call_timeout_seconds: 330,
    skill_id: null,
    skill_body: null,
    transport: { type: "stdio", command: "/blender", args: [] },
    revision: 1,
    status: "ready",
    diagnostic: null,
    discovered_at: null,
  };
  const configured = {
    role_id: null,
    role_name: null,
    defaults: {
      version: "v1",
      workspace_id: null,
      values: {
        skills: {},
        integrations: { blender: false },
        tools: {},
        system_information: false,
        change_plans: false,
        memory_save_on_events: true,
        delegation_max_active: 3,
        delegation_max_depth: 2,
        access_scope: "everywhere",
      },
      order: { skills: [], integrations: [], delegation_executors: [] },
    },
    role_overrides: null,
    role_values: null,
    overrides: { integrations: { blender: true } },
    effective: {
      skills: {},
      integrations: { blender: true },
      tools: {},
      system_information: false,
      change_plans: false,
      memory_save_on_events: true,
      delegation_max_active: 3,
      delegation_max_depth: 2,
      access_scope: "everywhere",
    },
    order: { skills: [], integrations: ["blender"], delegation_executors: [] },
  };
  const agent = {
    ...agentFixture(),
    integration_ids: ["blender"],
    memory_tools: [],
    skill_ids: [],
    skill_refs: [],
    settings: configured,
  };
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({
        data: { backends: [{ id: "stub", model: "tiny" }] },
      });
    if (path === "/agents")
      return Promise.resolve({ data: { items: [agent], next_cursor: null } });
    if (path === "/integrations") return Promise.resolve({ data: [] });
    if (path === "/mcp-integrations") return Promise.resolve({ data: [mcp] });
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  const disabled = {
    ...agent,
    integration_ids: [],
    settings: {
      ...configured,
      overrides: { integrations: { blender: false } },
      effective: {
        ...configured.effective,
        integrations: { blender: false },
      },
    },
  };
  mocks.patch
    .mockResolvedValueOnce({ data: disabled, response: { status: 200 } })
    .mockResolvedValueOnce({
      data: {
        ...disabled,
        settings: { ...disabled.settings, overrides: {} },
      },
      response: { status: 200 },
    });
  renderAgents();
  await openEdit();
  fireEvent.click(
    await screen.findByRole("switch", { name: "Blender Agent value" }),
  );
  await waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(1));
  expect(mocks.patch.mock.calls[0][1]).toEqual(
    expect.objectContaining({
      body: { settings: { overrides: { integrations: { blender: false } } } },
    }),
  );
  const reset = await screen.findByRole("button", {
    name: "Reset Blender Agent value",
  });
  await waitFor(() =>
    expect((reset as HTMLButtonElement).disabled).toBe(false),
  );
  fireEvent.click(reset);
  await waitFor(() => expect(mocks.patch).toHaveBeenCalledTimes(2));
  expect(mocks.patch.mock.calls[1][1]).toEqual(
    expect.objectContaining({
      body: { settings: { overrides: { integrations: { blender: null } } } },
    }),
  );
  connection.active_workspace_id = null;
});

it("waits for the MCP catalog and keeps shown defaults when it fails", async () => {
  connection.capabilities = ["agents", "integrations", "mcp-integrations"];
  let failMcp = false;
  mocks.get.mockImplementation((path: string) => {
    if (path === "/backends")
      return Promise.resolve({ data: { backends: [{ id: "stub" }] } });
    if (path === "/integrations")
      return Promise.resolve({
        data: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            has_api_key: true,
            status: "ready",
          },
        ],
      });
    if (path === "/mcp-integrations") {
      if (failMcp) return Promise.reject(new Error("mcp offline"));
      return Promise.resolve({
        data: [
          {
            id: "cad",
            name: "CAD server",
            idle_timeout_seconds: 900,
            call_timeout_seconds: 330,
            skill_id: null,
            skill_body: null,
            transport: { type: "stdio", command: "/cad", args: [] },
            revision: 1,
            status: "ready",
            diagnostic: null,
            discovered_at: null,
          },
        ],
      });
    }
    return Promise.resolve({ data: { items: [], next_cursor: null } });
  });
  mocks.post.mockResolvedValue({
    data: agentFixture({ id: "new", name: "Fallback MCP", max_steps: 100 }),
    response: { status: 201 },
  });
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Fallback MCP" },
  });
  expect(
    (await screen.findByLabelText(/CAD server/)) as HTMLInputElement,
  ).toBeTruthy();
  failMcp = true;
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  // A refresh showing the MCP failure keeps the native default usable.
  cleanup();
  renderAgents();
  fireEvent.click(await screen.findByRole("button", { name: "Create agent" }));
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Fallback MCP" },
  });
  expect(
    await screen.findByText("Could not load MCP connections."),
  ).toBeTruthy();
  expect(
    screen.getByText(/Integration defaults may be incomplete/),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/agents", {
      body: expect.objectContaining({ integration_ids: ["exa"] }),
    }),
  );
});
