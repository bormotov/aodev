// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { BoardRunForm, type InitialBoardRunMember } from "./BoardRunForm";

type SkillChoice =
  components["schemas"]["ProjectBoardRunSkills"]["items"][number];
type RunInput = components["schemas"]["ProjectBoardCardRunCreateV2"];
type Handler = (
  request: Request,
  url: URL,
) => Response | undefined | Promise<Response | undefined>;

const baseUrl = "https://example.test/v1";
const skillsPath = "/v1/workspaces/w/projects/p/board/run-skills";
const agents = [
  { id: "a1", name: "Writer", archived: false },
  { id: "a2", name: "Editor", archived: false },
];
const roles = [
  { id: "r1", name: "First role", archived: false },
  { id: "r2", name: "Second role", archived: false },
];
const sharedProject: SkillChoice = {
  skill_ref: "/w/p/Shared",
  name: "Shared",
  description: "Project shared guide",
  origin: "project",
};
const sharedBuiltIn: SkillChoice = {
  skill_ref: "/!/Shared",
  name: "Shared",
  description: "Built-in shared guide",
  origin: "built-in",
};
const explorer: SkillChoice = {
  skill_ref: "/!/openspec-explore",
  name: "openspec-explore",
  description: "Explore implementation options.",
  origin: "built-in",
};
const member = (
  agent_id = "a1",
  session_role_ids: string[] | undefined = ["r1"],
  display_name = "Writer",
): InitialBoardRunMember =>
  ({
    kind: "agent",
    id: `member-${agent_id}`,
    agent_id,
    display_name,
    session_role_ids,
  }) as InitialBoardRunMember;

function renderForm({
  props = {},
  handler,
}: {
  props?: Partial<Parameters<typeof BoardRunForm>[0]>;
  handler?: Handler;
} = {}) {
  const requests: Request[] = [];
  const fetch = vi.fn(async (request: Request) => {
    requests.push(request);
    const url = new URL(request.url);
    const handled = await handler?.(request, url);
    if (handled) return handled;
    if (url.pathname === "/v1/agents")
      return Response.json({ items: agents, next_cursor: null });
    if (url.pathname === "/v1/roles")
      return Response.json({ items: roles, next_cursor: null });
    if (url.pathname === skillsPath)
      return Response.json({ items: [sharedProject, sharedBuiltIn, explorer] });
    throw new Error(`Unexpected ${request.method} ${url.pathname}`);
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const onRun = vi.fn();
  const api = createApi(baseUrl, "", () => {});
  const initialProps: Parameters<typeof BoardRunForm>[0] = {
    api,
    baseUrl,
    workspaceId: "w",
    projectId: "p",
    initialMembers: [member()],
    sessionRoles: true,
    taskRunSkill: true,
    blocked: false,
    description: "For Friday",
    taskType: "task",
    pending: false,
    onCancel: vi.fn(),
    onRun,
    ...props,
  };
  const view = render(
    <QueryClientProvider client={cache}>
      <BoardRunForm {...initialProps} />
    </QueryClientProvider>,
  );
  return {
    ...view,
    fetch,
    onRun,
    requests,
    rerenderForm: (next: Partial<Parameters<typeof BoardRunForm>[0]>) =>
      view.rerender(
        <QueryClientProvider client={cache}>
          <BoardRunForm {...initialProps} {...next} />
        </QueryClientProvider>,
      ),
  };
}

function skillRequests(requests: Request[]) {
  return requests.filter(
    (request) => new URL(request.url).pathname === skillsPath,
  );
}

function deferred() {
  let release!: () => void;
  const promise = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { promise, release };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("omits the picker and choices request on older servers and plain launches", async () => {
  const { onRun, requests } = renderForm({
    props: { taskRunSkill: false },
  });
  const run = await screen.findByRole("button", { name: "Run" });
  await waitFor(() => expect(run).toBeEnabled());
  expect(screen.queryByText("Requested Skill")).toBeNull();
  expect(screen.queryByRole("searchbox", { name: "Search Skills" })).toBeNull();
  expect(skillRequests(requests)).toHaveLength(0);
  fireEvent.click(run);
  expect(onRun).toHaveBeenCalledTimes(1);
  const body = onRun.mock.calls[0][0] as RunInput;
  expect(body).toMatchObject({
    task_type: "task",
    agent_id: "a1",
    session_role_ids: ["r1"],
  });
  expect(body).not.toHaveProperty("skill_ref");
  expect(body).not.toHaveProperty("skill_name");
});

it("offers a searchable optional picker with None, disambiguated names and selected description", async () => {
  const { onRun } = renderForm();
  const none = await screen.findByRole("radio", { name: "None" });
  expect(none).toBeChecked();
  const projectChoice = await screen.findByRole("radio", {
    name: /Shared.*Project.*\/w\/p\/Shared/,
  });
  const builtInChoice = screen.getByRole("radio", {
    name: /Shared.*Built-in.*\/!\/Shared/,
  });
  expect(projectChoice).not.toBeChecked();
  expect(builtInChoice).not.toBeChecked();
  const search = screen.getByRole("searchbox", { name: "Search Skills" });
  fireEvent.change(search, { target: { value: "built-in" } });
  expect(
    screen.getByRole("radio", {
      name: /Shared.*Built-in.*\/!\/Shared/,
    }),
  ).toBeVisible();
  expect(screen.queryByRole("radio", { name: /Shared.*Project/ })).toBeNull();
  fireEvent.change(search, { target: { value: "no such skill" } });
  expect(screen.getByText("No Skills match the search.")).toBeVisible();
  expect(screen.getByRole("radio", { name: "None" })).toBeVisible();
  fireEvent.change(search, { target: { value: "" } });

  const run = screen.getByRole("button", { name: "Run" });
  const refreshedChoice = screen.getByRole("radio", {
    name: /Shared.*Project/,
  });
  fireEvent.click(refreshedChoice);
  expect(refreshedChoice).toBeChecked();
  expect(screen.getByText("Project shared guide")).toBeVisible();
  fireEvent.click(run);
  const first = onRun.mock.calls[0][0] as RunInput;
  expect(first).toMatchObject({
    agent_id: "a1",
    session_role_ids: ["r1"],
    skill_ref: "/w/p/Shared",
  });
  expect(first).not.toHaveProperty("skill_name");
  fireEvent.click(run);
  expect((onRun.mock.calls[1][0] as RunInput).launch_id).toBe(first.launch_id);

  fireEvent.click(screen.getByRole("radio", { name: /Shared.*Built-in/ }));
  expect(screen.getByText("Built-in shared guide")).toBeVisible();
  fireEvent.click(run);
  const second = onRun.mock.calls[2][0] as RunInput;
  expect(second.skill_ref).toBe("/!/Shared");
  expect(second.launch_id).not.toBe(first.launch_id);

  fireEvent.change(search, { target: { value: "Shared" } });
  fireEvent.click(screen.getByRole("radio", { name: "None" }));
  expect(screen.getByRole("radio", { name: "None" })).toBeChecked();
  expect(screen.queryByText("Built-in shared guide")).toBeNull();
  expect(search).toHaveValue("");
  fireEvent.click(run);
  const plain = onRun.mock.calls[3][0] as RunInput;
  expect(plain).not.toHaveProperty("skill_ref");
  expect(plain.launch_id).not.toBe(first.launch_id);
});

it("retains a selection across role edits only after validating it and requires an explicit choice when lost", async () => {
  const roleGate = deferred();
  const { onRun, requests } = renderForm({
    handler: async (_request, url) => {
      if (url.pathname !== skillsPath) return undefined;
      const selectedRoles = url.searchParams.getAll("session_role_ids");
      if (selectedRoles.join(",") === "r1,r2") {
        await roleGate.promise;
        return Response.json({ items: [sharedProject] });
      }
      if (selectedRoles.join(",") === "r2") {
        return Response.json({ items: [sharedBuiltIn] });
      }
      return Response.json({ items: [sharedProject] });
    },
    props: { sessionRoles: true },
  });
  const projectChoice = await screen.findByRole("radio", {
    name: /Shared.*Project/,
  });
  fireEvent.click(projectChoice);
  const run = screen.getByRole("button", { name: "Run" });
  expect(run).toBeEnabled();

  fireEvent.click(screen.getByText("Roles", { exact: true }));
  fireEvent.click(await screen.findByRole("checkbox", { name: "Second role" }));
  await waitFor(() =>
    expect(
      skillRequests(requests).some(
        (request) =>
          new URL(request.url).searchParams
            .getAll("session_role_ids")
            .join(",") === "r1,r2",
      ),
    ).toBe(true),
  );
  expect(screen.getByText("Checking the selected Skill…")).toBeVisible();
  expect(run).toBeDisabled();
  fireEvent.click(run);
  expect(onRun).not.toHaveBeenCalled();
  await act(async () => {
    roleGate.release();
  });
  await waitFor(() => expect(run).toBeEnabled());
  expect(projectChoice).toBeChecked();

  fireEvent.click(screen.getByRole("checkbox", { name: "First role" }));
  const invalid = await screen.findByText(
    /The requested Skill “Shared” is no longer available/,
  );
  expect(invalid).toBeVisible();
  expect(run).toBeDisabled();
  fireEvent.click(run);
  expect(onRun).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("radio", { name: "None" }));
  expect(screen.getByRole("radio", { name: "None" })).toBeChecked();
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  expect(onRun).toHaveBeenCalledTimes(1);
  expect(onRun.mock.calls[0][0]).not.toHaveProperty("skill_ref");
});

it("discards obsolete delayed responses after changing the agent and clears the selection", async () => {
  const oldAgentGate = deferred();
  const newAgentGate = deferred();
  const { requests } = renderForm({
    handler: async (_request, url) => {
      if (url.pathname !== skillsPath) return undefined;
      const agentId = url.searchParams.get("agent_id");
      if (agentId === "a1") {
        await oldAgentGate.promise;
        return Response.json({ items: [sharedProject] });
      }
      await newAgentGate.promise;
      return Response.json({ items: [sharedBuiltIn] });
    },
  });
  // The first response is still pending, so the picker shows its loading state.
  expect(await screen.findByText("Loading Skills…")).toBeVisible();
  const agentSelect = screen.getByLabelText("Agent");
  fireEvent.change(agentSelect, { target: { value: "a2" } });
  expect(screen.getByRole("radio", { name: "None" })).toBeChecked();
  await waitFor(() =>
    expect(
      skillRequests(requests).some(
        (request) => new URL(request.url).searchParams.get("agent_id") === "a2",
      ),
    ).toBe(true),
  );
  await act(async () => {
    newAgentGate.release();
  });
  expect(
    await screen.findByRole("radio", {
      name: /Shared.*Built-in/,
    }),
  ).toBeVisible();
  await act(async () => {
    oldAgentGate.release();
  });
  await waitFor(() =>
    expect(screen.queryByRole("radio", { name: /Shared.*Project/ })).toBeNull(),
  );
  expect(screen.getByRole("radio", { name: /Shared.*Built-in/ })).toBeVisible();
});

it("allows a plain launch when choices fail and offers Retry or None for a selected Skill", async () => {
  let fail = true;
  const { onRun, requests } = renderForm({
    handler: (_request, url) => {
      if (url.pathname !== skillsPath) return undefined;
      if (fail)
        return Response.json(
          { title: "Temporarily unavailable", code: "server_error" },
          { status: 503 },
        );
      return Response.json({ items: [sharedProject] });
    },
  });
  const run = await screen.findByRole("button", { name: "Run" });
  expect(
    await screen.findByText("Could not load available Skills."),
  ).toBeVisible();
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  expect(onRun).toHaveBeenCalledTimes(1);
  expect(onRun.mock.calls[0][0]).not.toHaveProperty("skill_ref");

  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  const choice = await screen.findByRole("radio", {
    name: /Shared.*Project/,
  });
  fireEvent.click(choice);
  fail = true;
  fireEvent.click(screen.getByText("Roles", { exact: true }));
  fireEvent.click(await screen.findByRole("checkbox", { name: "Second role" }));
  expect(
    await screen.findByText(/Could not refresh the requested Skill “Shared”/),
  ).toBeVisible();
  expect(run).toBeDisabled();
  const before = skillRequests(requests).length;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() =>
    expect(skillRequests(requests).length).toBeGreaterThan(before),
  );
  expect(run).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "None" }));
  expect(screen.getByRole("radio", { name: "None" })).toBeChecked();
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  expect(onRun).toHaveBeenCalledTimes(2);
  expect(onRun.mock.calls[1][0]).not.toHaveProperty("skill_ref");
});

it("clears the selection when switching to group and scenario forms", async () => {
  const { onRun, requests, rerenderForm } = renderForm();
  const choice = await screen.findByRole("radio", {
    name: /Shared.*Project/,
  });
  fireEvent.click(choice);
  expect(choice).toBeChecked();

  fireEvent.click(screen.getByRole("button", { name: "Add agent" }));
  expect(screen.queryByText("Requested Skill")).toBeNull();
  expect(skillRequests(requests)).toHaveLength(1);
  const names = screen.getAllByLabelText("Name");
  fireEvent.change(names[1], { target: { value: "Second" } });
  const run = screen.getByRole("button", { name: "Run" });
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  const group = onRun.mock.calls[0][0] as RunInput;
  expect(group).toHaveProperty("agent_participants");
  expect(group).not.toHaveProperty("skill_ref");

  fireEvent.click(screen.getAllByRole("button", { name: "Remove agent" })[1]);
  expect(await screen.findByText("Requested Skill")).toBeVisible();
  expect(screen.getByRole("radio", { name: "None" })).toBeChecked();
  const requestsBeforeScenario = skillRequests(requests).length;

  fireEvent.click(screen.getByRole("radio", { name: /Shared.*Project/ }));
  rerenderForm({ taskType: "ideas" });
  await waitFor(() => expect(screen.queryByText("Requested Skill")).toBeNull());
  expect(screen.queryByRole("searchbox", { name: "Search Skills" })).toBeNull();
  expect(skillRequests(requests)).toHaveLength(requestsBeforeScenario);
  rerenderForm({ taskType: "task" });
  expect(await screen.findByText("Requested Skill")).toBeVisible();
  expect(screen.getByRole("radio", { name: "None" })).toBeChecked();
});

it("never queries choices for scenario cards", async () => {
  const { requests } = renderForm({
    props: {
      taskType: "ideas",
      initialMembers: [
        member("a1", ["r1"], "First"),
        member("a2", ["r1"], "Second"),
      ],
    },
  });
  const run = await screen.findByRole("button", { name: "Run" });
  await waitFor(() => expect(run).toBeEnabled());
  expect(screen.queryByText("Requested Skill")).toBeNull();
  expect(skillRequests(requests)).toHaveLength(0);
});
