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
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, createApi } from "../../api/client";
import { AgentLayeredSettings, Roles } from "./Roles";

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
  version: "1",
  capabilities: ["agent-roles"],
  active_workspace_id: null,
};
const role = {
  id: "r1",
  name: "Developer",
  archived: false,
  defaults: {},
  overrides: {},
  effective: {},
  order: {},
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("opens role creation in the detail pane and keeps filtering in the list", async () => {
  const user = userEvent.setup();
  mocks.get.mockResolvedValue({ data: { items: [role], next_cursor: null } });
  mocks.post.mockResolvedValue({
    data: { ...role, id: "r-created", name: "Researcher" },
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  const create = await screen.findByRole("button", { name: "Create role" });
  expect(create.closest(".page-header")).not.toBeNull();
  expect(create.className).toContain("btn-primary");
  const filter = screen.getByLabelText("Filter roles");
  await user.type(filter, "absent");
  expect(screen.queryByRole("link", { name: "Developer" })).toBeNull();
  await user.clear(filter);
  const roleLink = screen.getByRole("link", { name: "Developer" });
  expect(roleLink.getAttribute("href")).toBe("#/roles/r1");
  expect(
    roleLink.compareDocumentPosition(
      screen.getByRole("switch", { name: "Show archived" }),
    ) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  await user.click(create);
  await user.type(screen.getByLabelText("Role name"), "Researcher");
  await user.click(screen.getAllByRole("button", { name: "Create role" })[1]);
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith("/roles", {
      body: { name: "Researcher" },
    }),
  );
  await user.click(create);
  await user.type(screen.getByLabelText("Role name"), "Second role");
  await user.click(screen.getAllByRole("button", { name: "Create role" })[1]);
  await waitFor(() =>
    expect(mocks.post).toHaveBeenLastCalledWith("/roles", {
      body: { name: "Second role" },
    }),
  );
});

it("opens a linked role and shows inherited switches and readable skill names", async () => {
  mocks.get.mockResolvedValue({
    data: {
      items: [
        {
          ...role,
          defaults: { values: { skills: { "/w/asking-the-user": true } } },
          effective: { skills: { "/w/asking-the-user": true } },
        },
      ],
      next_cursor: null,
    },
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles
        connection={connection}
        onUnauthorized={() => {}}
        selectedRoleId={role.id}
      />
    </QueryClientProvider>,
  );
  expect(
    (await screen.findByRole("link", { name: "Developer" })).getAttribute(
      "aria-current",
    ),
  ).toBe("true");
  expect(await screen.findByText("Asking the user")).toBeTruthy();
  expect(screen.getAllByText("System defaults").length).toBeGreaterThan(0);
  expect(screen.getAllByText("Role value").length).toBeGreaterThan(0);
  const systemValue = screen.getByRole("switch", {
    name: "Asking the user System defaults",
  });
  expect((systemValue as HTMLInputElement).checked).toBe(true);
  expect((systemValue as HTMLInputElement).disabled).toBe(true);
  expect(
    screen.getByRole("switch", { name: "Asking the user Role value" }),
  ).toBeTruthy();
  expect(screen.queryByText("true")).toBeNull();
});

it("keeps role actions at the bottom of the detail instead of in the list", async () => {
  const prompt = vi.spyOn(window, "prompt").mockReturnValue("Developer copy");
  mocks.get.mockResolvedValue({
    data: { items: [role], next_cursor: null },
  });
  mocks.post.mockResolvedValue({
    data: { ...role, id: "r-copy", name: "Developer copy" },
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("link", { name: "Developer" }));
  const list = screen.getByRole("list", { name: "Roles" });
  expect(within(list).queryByRole("button", { name: "Duplicate" })).toBeNull();
  const detail = screen.getByRole("region", { name: "Role details" });
  const duplicate = within(detail).getByRole("button", { name: "Duplicate" });
  const archive = within(detail).getByRole("button", { name: "Archive role" });
  const actions = duplicate.closest(".final-actions") as HTMLElement;
  expect(archive.parentElement).toBe(actions);
  expect(
    within(actions)
      .getAllByRole("button")
      .filter((button) => !button.classList.contains("action-overflow"))
      .map((button) => button.getAttribute("aria-label")),
  ).toEqual(["Save role", "Reset all overrides", "Duplicate", "Archive role"]);
  fireEvent.click(duplicate);
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith(
      "/roles/{role_id}/duplicate",
      expect.objectContaining({ body: { name: "Developer copy" } }),
    ),
  );
  prompt.mockRestore();
});

it("hides archived roles until requested and restores selected archived roles", async () => {
  mocks.get.mockImplementation((_path: string, options) =>
    Promise.resolve({
      data: {
        items: options.params.query.include_archived
          ? [role, { ...role, id: "r2", name: "Apple", archived: true }]
          : [role],
        next_cursor: null,
      },
    }),
  );
  mocks.post.mockResolvedValue({
    data: { ...role, id: "r2", name: "Apple", archived: false },
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Developer")).toBeTruthy();
  expect(screen.queryByText("Apple · Archived")).toBeNull();
  fireEvent.click(screen.getByLabelText("Show archived"));
  expect(await screen.findByText("Apple · Archived")).toBeTruthy();
  expect(
    within(screen.getByRole("list", { name: "Roles" }))
      .getAllByRole("link")
      .map((link) => link.textContent),
  ).toEqual(["Apple · Archived", "Developer"]);
  fireEvent.click(screen.getByRole("link", { name: "Apple · Archived" }));
  fireEvent.click(screen.getByRole("button", { name: "Restore role" }));
  await waitFor(() =>
    expect(mocks.post).toHaveBeenCalledWith(
      "/roles/{role_id}/restore",
      expect.objectContaining({ params: { path: { role_id: "r2" } } }),
    ),
  );
});

it("keeps an explicit switch pin when toggled back to its default", async () => {
  const configured = {
    ...role,
    defaults: { values: { skills: { "/w/review": false } } },
    effective: { skills: { "/w/review": false } },
  };
  mocks.get.mockResolvedValue({
    data: { items: [configured], next_cursor: null },
  });
  mocks.patch.mockResolvedValue({
    data: { ...configured, overrides: { skills: { "/w/review": false } } },
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("link", { name: "Developer" }));
  const user = userEvent.setup();
  const control = await screen.findByRole("switch", {
    name: "Review Role value",
  });
  expect(
    control.closest(".layered-setting")?.classList.contains("is-overridden"),
  ).toBe(false);
  await user.click(control);
  expect((control as HTMLInputElement).checked).toBe(true);
  await user.keyboard(" ");
  expect((control as HTMLInputElement).checked).toBe(false);
  expect(
    control.closest(".layered-setting")?.classList.contains("is-overridden"),
  ).toBe(true);
  const reset = screen.getByRole("button", {
    name: "Reset Review Role value",
  });
  expect(reset.parentElement?.firstElementChild?.tagName).toBe("LABEL");
  expect((reset as HTMLButtonElement).disabled).toBe(false);
  const saveButtons = screen.getAllByRole("button", { name: "Save role" });
  fireEvent.click(saveButtons[saveButtons.length - 1]);
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/roles/{role_id}",
      expect.objectContaining({
        body: { overrides: { skills: { "/w/review": false } } },
      }),
    ),
  );
});

it("shows linked active and archived agents when an archive is blocked", async () => {
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve({
      data:
        path === "/roles"
          ? { items: [role], next_cursor: null }
          : {
              items: [
                {
                  id: "agent-1",
                  name: "Archived agent",
                  archived: true,
                  workspace_id: null,
                },
              ],
              next_cursor: null,
            },
    }),
  );
  mocks.post.mockRejectedValue(
    new ApiError(409, {
      type: "about:blank",
      title: "Conflict",
      status: 409,
      detail: "Role is referenced",
      code: "role_in_use",
    }),
  );
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("link", { name: "Developer" }));
  fireEvent.click(screen.getByRole("button", { name: "Archive role" }));
  expect(
    (await screen.findByRole("link", { name: "Archived agent" })).getAttribute(
      "href",
    ),
  ).toBe("#/agents/agent-1");
  expect(
    screen.getByRole("link", { name: "Archived agent" }).closest("li")
      ?.textContent,
  ).toContain("Archived");
});

it("resets a scalar pin back to inheritance", async () => {
  const configured = {
    ...role,
    defaults: { values: { system_information: false } },
    effective: { system_information: true },
    overrides: { system_information: true },
  };
  mocks.get.mockResolvedValue({
    data: { items: [configured], next_cursor: null },
  });
  mocks.patch.mockResolvedValue({ data: { ...configured, overrides: {} } });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("link", { name: "Developer" }));
  expect(
    screen.queryByRole("switch", { name: /Propose change plans/ }),
  ).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "Reset System information Role value" }),
  );
  expect(
    screen
      .getByRole("switch", { name: "System information Role value" })
      .getAttribute("aria-checked"),
  ).toBe("false");
  const saveButtons = screen.getAllByRole("button", { name: "Save role" });
  fireEvent.click(saveButtons[saveButtons.length - 1]);
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/roles/{role_id}",
      expect.objectContaining({
        body: { overrides: { system_information: null } },
      }),
    ),
  );
});

it("keeps proposal inheritance and explicit false independent on an agent", async () => {
  const values = { system_information: true, change_plans: true };
  type Agent = ComponentProps<typeof AgentLayeredSettings>["agent"];
  const settings = {
    defaults: { values: { ...values, change_plans: false } },
    role_name: "Developer",
    role_values: values,
    overrides: {},
    effective: values,
  } as Agent["settings"];
  const agent = { id: "agent-1", settings } as Agent;
  const api = createApi(connection.baseUrl, connection.token, () => {});
  const onSaved = vi.fn();
  const pinned = {
    ...agent,
    settings: {
      ...settings,
      overrides: { change_plans: false },
      effective: { ...values, change_plans: false },
    },
  } as Agent;
  mocks.patch.mockResolvedValue({ data: pinned });
  const editor = render(
    <AgentLayeredSettings
      agent={agent}
      api={api}
      connection={connection}
      onSaved={onSaved}
    />,
  );
  const proposal = () =>
    screen.getByRole("switch", { name: "Propose change plans Agent value" });
  expect(proposal().getAttribute("aria-checked")).toBe("true");
  fireEvent.click(proposal());
  await waitFor(() => expect(onSaved).toHaveBeenCalledWith(pinned));
  expect(mocks.patch).toHaveBeenLastCalledWith(
    "/agents/{agent_id}",
    expect.objectContaining({
      body: { settings: { overrides: { change_plans: false } } },
    }),
  );
  editor.rerender(
    <AgentLayeredSettings
      agent={pinned}
      api={api}
      connection={connection}
      onSaved={onSaved}
    />,
  );
  expect(proposal().getAttribute("aria-checked")).toBe("false");
  expect(
    screen
      .getByRole("switch", { name: "System information Agent value" })
      .getAttribute("aria-checked"),
  ).toBe("true");
  fireEvent.click(
    screen.getByRole("button", {
      name: "Reset Propose change plans Agent value",
    }),
  );
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        body: { settings: { overrides: { change_plans: null } } },
      }),
    ),
  );
});

it("preserves unsaved role setting drafts when the role query refreshes", async () => {
  const configured = {
    ...role,
    defaults: { values: { skills: { "/w/review": false } } },
    effective: { skills: { "/w/review": false } },
  };
  mocks.get.mockResolvedValue({
    data: { items: [configured], next_cursor: null },
  });
  mocks.patch.mockResolvedValue({
    data: { ...configured, name: "Developer renamed" },
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("link", { name: "Developer" }));
  const detail = screen.getByRole("region", { name: "Role details" });
  const toggle = within(detail).getByRole("switch", {
    name: "Review Role value",
  });
  fireEvent.click(toggle);
  fireEvent.change(within(detail).getByLabelText("Role name"), {
    target: { value: "Developer renamed" },
  });
  fireEvent.click(
    within(detail).getAllByRole("button", { name: "Save role" })[0],
  );
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/roles/{role_id}",
      expect.objectContaining({ body: { name: "Developer renamed" } }),
    ),
  );
  expect(
    (
      within(detail).getByRole("switch", {
        name: "Review Role value",
      }) as HTMLInputElement
    ).checked,
  ).toBe(true);
});

it("shows MCP integration names in the role editor and saves grants and resets", async () => {
  connection.capabilities = ["agent-roles", "integrations", "mcp-integrations"];
  let selectedRole = {
    ...role,
    defaults: {
      values: { integrations: { exa: true, "cad-demo": false } },
    },
    effective: {
      integrations: { exa: true, "cad-demo": false },
    },
    overrides: {},
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/roles")
      return { data: { items: [selectedRole], next_cursor: null } };
    if (path === "/integrations")
      return {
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
      };
    if (path === "/mcp-integrations")
      return {
        data: [
          {
            id: "cad-demo",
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
      };
    return { data: { items: [], next_cursor: null } };
  });
  mocks.patch.mockImplementation(
    (
      _path: string,
      options?: { body?: { overrides?: Record<string, unknown> } },
    ) => {
      selectedRole = {
        ...selectedRole,
        overrides: options?.body?.overrides ?? {},
      };
      return { data: selectedRole };
    },
  );
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("link", { name: "Developer" }));
  const system = (await screen.findByRole("switch", {
    name: "CAD server System defaults",
  })) as HTMLInputElement;
  expect(system.checked).toBe(false);
  expect(system.disabled).toBe(true);
  const grant = screen.getByRole("switch", {
    name: "CAD server Role value",
  });
  expect(grant.getAttribute("aria-checked")).toBe("false");
  fireEvent.click(grant);
  const saves = screen.getAllByRole("button", { name: "Save role" });
  fireEvent.click(saves[saves.length - 1]);
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/roles/{role_id}",
      expect.objectContaining({
        body: { overrides: { integrations: { "cad-demo": true } } },
      }),
    ),
  );
  await waitFor(() =>
    expect(
      screen
        .getByRole("switch", { name: "CAD server Role value" })
        .getAttribute("aria-checked"),
    ).toBe("true"),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Reset CAD server Role value" }),
  );
  const afterReset = screen.getAllByRole("button", { name: "Save role" });
  fireEvent.click(afterReset[afterReset.length - 1]);
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/roles/{role_id}",
      expect.objectContaining({
        body: { overrides: { integrations: { "cad-demo": null } } },
      }),
    ),
  );
  connection.capabilities = ["agent-roles"];
});

it("bulk edits MCP integration grants and preserves the draft across a role refresh", async () => {
  connection.capabilities = ["agent-roles", "integrations", "mcp-integrations"];
  let selectedRole = {
    ...role,
    defaults: {
      values: { integrations: { exa: true, "cad-demo": false } },
    },
    effective: {
      integrations: { exa: true, "cad-demo": false },
    },
    overrides: {},
  };
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/roles")
      return { data: { items: [selectedRole], next_cursor: null } };
    if (path === "/integrations")
      return {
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
      };
    if (path === "/mcp-integrations")
      return {
        data: [
          {
            id: "cad-demo",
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
      };
    return { data: { items: [], next_cursor: null } };
  });
  mocks.patch.mockImplementation(
    (_path: string, options?: { body?: Record<string, unknown> }) => {
      const body = options?.body as {
        name?: string;
        overrides?: Record<string, unknown>;
      };
      selectedRole = {
        ...selectedRole,
        ...(body.name ? { name: body.name } : {}),
        ...(body.overrides ? { overrides: body.overrides } : {}),
      };
      return { data: selectedRole };
    },
  );
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Roles connection={connection} onUnauthorized={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("link", { name: "Developer" }));
  const cad = (await screen.findByRole("switch", {
    name: "CAD server Role value",
  })) as HTMLInputElement;
  fireEvent.click(cad);
  fireEvent.change(screen.getByLabelText("Role name"), {
    target: { value: "Developer renamed" },
  });
  const saveButtons = screen.getAllByRole("button", { name: "Save role" });
  fireEvent.click(saveButtons[0]);
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/roles/{role_id}",
      expect.objectContaining({ body: { name: "Developer renamed" } }),
    ),
  );
  expect(
    (
      (await screen.findByRole("switch", {
        name: "CAD server Role value",
      })) as HTMLInputElement
    ).checked,
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Enable all" }));
  const afterBulk = screen.getAllByRole("button", { name: "Save role" });
  fireEvent.click(afterBulk[afterBulk.length - 1]);
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenLastCalledWith(
      "/roles/{role_id}",
      expect.objectContaining({
        body: {
          overrides: {
            integrations: { exa: true, "cad-demo": true },
          },
        },
      }),
    ),
  );
  connection.capabilities = ["agent-roles"];
});
