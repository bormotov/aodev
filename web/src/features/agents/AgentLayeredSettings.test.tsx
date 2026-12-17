// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { AgentLayeredSettings } from "./Roles";

const mocks = vi.hoisted(() => ({ patch: vi.fn() }));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({ PATCH: mocks.patch }),
}));
const agent = {
  id: "a1",
  name: "Agent",
  backend_id: "stub",
  model: null,
  system_prompt: "",
  max_steps: 10,
  archived: false,
  settings: {
    role_id: "r1",
    role_name: "Reviewer",
    defaults: {
      version: "v1",
      workspace_id: null,
      values: { tools: { memory_search: true } },
      order: { skills: [], integrations: [], delegation_executors: [] },
    },
    role_overrides: {},
    role_values: { tools: { memory_search: true } },
    overrides: {},
    effective: { tools: { memory_search: true } },
    order: { skills: [], integrations: [], delegation_executors: [] },
  },
} as components["schemas"]["Agent"];
const baseSettings = agent.settings as NonNullable<typeof agent.settings>;

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("shows parent values and saves a sparse explicit agent override", async () => {
  mocks.patch.mockResolvedValue({ data: agent });
  const saved = vi.fn();
  render(
    <AgentLayeredSettings
      agent={agent}
      api={{ PATCH: mocks.patch } as never}
      onSaved={saved}
    />,
  );
  expect(screen.getAllByText("Reviewer").length).toBeGreaterThan(0);
  const system = screen.getByRole("switch", {
    name: "memory_search System defaults",
  }) as HTMLInputElement;
  const roleValue = screen.getByRole("switch", {
    name: "memory_search Reviewer",
  }) as HTMLInputElement;
  expect(system.disabled).toBe(true);
  expect(roleValue.disabled).toBe(true);
  const toggle = screen.getByRole("switch", {
    name: "memory_search Agent value",
  });
  fireEvent.click(toggle);
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        body: { settings: { overrides: { tools: { memory_search: false } } } },
      }),
    ),
  );
});

it("resets every sparse setting on the form", async () => {
  const configured = {
    ...agent,
    settings: {
      ...baseSettings,
      overrides: {
        tools: { memory_search: false },
        access_scope: "project" as const,
      },
      effective: {
        ...baseSettings.effective,
        tools: { memory_search: false },
        access_scope: "project" as const,
      },
    },
  };
  mocks.patch.mockResolvedValue({ data: configured });
  render(
    <AgentLayeredSettings
      agent={configured}
      api={{ PATCH: mocks.patch } as never}
      onSaved={() => {}}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Reset all overrides" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        body: {
          settings: {
            overrides: expect.objectContaining({
              tools: { memory_search: null },
              access_scope: null,
            }),
          },
        },
      }),
    ),
  );
});

it("keeps the Role column explicit when the agent has no role", () => {
  const unassigned = {
    ...agent,
    settings: { ...baseSettings, role_id: null, role_name: null },
  };
  render(
    <AgentLayeredSettings
      agent={unassigned}
      api={{ PATCH: mocks.patch } as never}
      onSaved={() => {}}
    />,
  );
  expect(screen.getAllByText("No role").length).toBeGreaterThan(0);
});

it("shows enabled and excluded built-in Skills without a role and resets an exclusion", async () => {
  const skills = { "/!/understanding-aodev": true, "/!/other-guide": true };
  const configured = {
    ...agent,
    settings: {
      ...baseSettings,
      role_id: null,
      role_name: null,
      defaults: { ...baseSettings.defaults, values: { skills } },
      role_values: null,
      overrides: { skills: { "/!/understanding-aodev": false } },
      effective: { skills: { ...skills, "/!/understanding-aodev": false } },
    },
  };
  mocks.patch.mockResolvedValue({ data: configured });
  render(
    <AgentLayeredSettings
      agent={configured}
      api={{ PATCH: mocks.patch } as never}
      onSaved={() => {}}
    />,
  );
  expect(screen.getByText("/!/understanding-aodev")).toBeTruthy();
  expect(screen.getByText("/!/other-guide")).toBeTruthy();
  const excluded = screen.getByRole("switch", {
    name: "Understanding aodev Agent value",
  }) as HTMLInputElement;
  expect(excluded.checked).toBe(false);
  fireEvent.click(
    screen.getByRole("button", {
      name: "Reset Understanding aodev Agent value",
    }),
  );
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        body: {
          settings: {
            overrides: { skills: { "/!/understanding-aodev": null } },
          },
        },
      }),
    ),
  );
});

it("applies group operations to every current tool setting", async () => {
  const tools = { memory_search: true, memory_read: true };
  const configured = {
    ...agent,
    settings: {
      ...baseSettings,
      defaults: { ...baseSettings.defaults, values: { tools } },
      role_values: { tools },
      effective: { tools },
    },
  };
  mocks.patch.mockResolvedValue({ data: configured });
  render(
    <AgentLayeredSettings
      agent={configured}
      api={{ PATCH: mocks.patch } as never}
      onSaved={() => {}}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Disable all" }));
  await waitFor(() =>
    expect(mocks.patch).toHaveBeenCalledWith(
      "/agents/{agent_id}",
      expect.objectContaining({
        body: {
          settings: {
            overrides: { tools: { memory_search: false, memory_read: false } },
          },
        },
      }),
    ),
  );
});
