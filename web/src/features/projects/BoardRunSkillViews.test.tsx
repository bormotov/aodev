// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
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
import { afterEach, expect, it, vi } from "vitest";
import { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import type { ConnectionInfo } from "../connection/Connection";
import { BoardTab } from "../panel/BoardTab";
import type { BoardSnapshot } from "./boardPresentation";
import { ProjectBoardView } from "./ProjectBoardView";

const baseUrl = "https://example.test/v1";
const boardPath = "/v1/workspaces/w/projects/p/board";
const skillsPath = `${boardPath}/run-skills`;
const isRunPost = (request: Request, url: URL) =>
  request.method === "POST" && url.pathname.endsWith("/board/cards/card/runs");
type Handler = (
  request: Request,
  url: URL,
) => Response | undefined | Promise<Response | undefined>;
const project = {
  id: "p",
  workspace_id: "w",
  name: "Atlas",
  directory: null,
  board_enabled: true,
};
const explorer = {
  skill_ref: "/!/openspec-explore",
  name: "openspec-explore",
  description: "Explore implementation options.",
  origin: "built-in" as const,
};
const shared = {
  skill_ref: "/w/p/Shared",
  name: "Shared",
  description: "Project shared guide.",
  origin: "project" as const,
};
const baseBoard: BoardSnapshot = {
  project_id: "p",
  columns: [
    { id: "back", role: "backlog", label: "Backlog" },
    { id: "doing", role: "in_progress", label: "In progress" },
    { id: "done", role: "done", label: "Done" },
  ],
  cards: [
    {
      id: "card",
      column_id: "back",
      title: "Write notes",
      description: "For Friday",
      taker: null,
      task_type: "task",
      active_workers: [],
      result_count: 0,
    },
  ],
  transitions: [],
};

function connection(capabilities: string[]): ConnectionInfo {
  return {
    baseUrl,
    token: "",
    version: "1.0",
    implementation: "test",
    capabilities: ["projects", "project-kanban-board", ...capabilities],
    active_workspace_id: "w",
  };
}

const skillCapabilities = [
  "project-board-runs",
  "task-result-history",
  "task-run-skill",
];

function projectSetup(handler: Handler, capabilities = skillCapabilities) {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const handled = await handler(request, url);
    if (handled) return handled;
    if (url.pathname === "/v1/agents")
      return Response.json({
        items: [{ id: "a1", name: "Writer", archived: false }],
        next_cursor: null,
      });
    if (url.pathname === boardPath) return Response.json(baseBoard);
    if (url.pathname === `${boardPath}/cards/card`)
      return Response.json(baseBoard.cards[0]);
    if (url.pathname === skillsPath)
      return Response.json({ items: [explorer, shared] });
    throw new Error(`Unexpected ${request.method} ${url.pathname}`);
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <ProjectBoardView
        api={createApi(baseUrl, "", () => {})}
        connection={connection(capabilities)}
        project={project}
        cardId="card"
      />
    </QueryClientProvider>,
  );
  return { fetch };
}

function panelSetup(
  handler: Handler,
  options: {
    board?: BoardSnapshot;
    capabilities?: string[];
    session?: Partial<components["schemas"]["Session"]>;
  } = {},
) {
  const board = options.board ?? baseBoard;
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const handled = await handler(request, url);
    if (handled) return handled;
    if (url.pathname === "/v1/agents")
      return Response.json({
        items: [{ id: "a1", name: "Writer", archived: false }],
        next_cursor: null,
      });
    if (url.pathname === boardPath) return Response.json(board);
    if (url.pathname === `${boardPath}/cards/card`)
      return Response.json(board.cards[0]);
    if (url.pathname === skillsPath)
      return Response.json({ items: [explorer, shared] });
    if (url.pathname === `${boardPath}/cards/card/runs`)
      return Response.json({ items: [] });
    throw new Error(`Unexpected ${request.method} ${url.pathname}`);
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <BoardTab
        connection={connection(options.capabilities ?? skillCapabilities)}
        onUnauthorized={vi.fn()}
        workspaceId="w"
        projectId="p"
        projectName={project.name}
        cardId="card"
        cardHref={(id) => `#/sessions/s1/panel/board/cards/${id}`}
        boardHref="#/sessions/s1/panel/board"
        session={
          {
            id: "s1",
            session_participants: [
              { kind: "user", id: "u" },
              {
                kind: "agent",
                id: "m1",
                agent_id: "a1",
                display_name: "Writer",
              },
            ],
            ...options.session,
          } as components["schemas"]["Session"]
        }
        sessionHref={(id) => `#/sessions/${id}`}
      />
    </QueryClientProvider>,
  );
  return { fetch };
}

async function fillAndSelectSkill(
  scope: ReturnType<typeof within>,
  name = "openspec-explore",
) {
  const radio = await scope.findByRole("radio", { name: new RegExp(name) });
  fireEvent.click(radio);
  expect(radio).toBeChecked();
  return radio;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "#/");
});

it("wires the picker into the project board dialog, keeps retry launch IDs and resets on a new launch", async () => {
  const launches: components["schemas"]["ProjectBoardCardRunCreateV2"][] = [];
  projectSetup(async (request, url) => {
    if (isRunPost(request, url)) {
      launches.push(await request.json());
      return Response.json(
        { title: "Temporarily unavailable", code: "server_error" },
        { status: 503 },
      );
    }
    return undefined;
  });
  const trigger = await screen.findByRole("button", { name: "Run" });
  fireEvent.click(trigger);
  let dialog = within(
    await screen.findByRole("dialog", { name: "Run “Write notes”" }),
  );
  fireEvent.click(await dialog.findByRole("button", { name: "Add agent" }));
  fireEvent.change(await dialog.findByLabelText("Agent"), {
    target: { value: "a1" },
  });
  await fillAndSelectSkill(dialog);
  expect(dialog.getByText("Explore implementation options.")).toBeVisible();
  const search = dialog.getByRole("searchbox", { name: "Search Skills" });
  fireEvent.change(search, { target: { value: "Shared" } });
  expect(dialog.queryByRole("radio", { name: /openspec-explore/ })).toBeNull();
  fireEvent.change(search, { target: { value: "" } });
  await fillAndSelectSkill(dialog);
  const run = dialog.getByRole("button", { name: "Run" });
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(1));
  expect(launches[0]).toMatchObject({
    agent_id: "a1",
    skill_ref: "/!/openspec-explore",
  });
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(2));
  expect(launches[1]).toEqual(launches[0]);

  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  dialog = within(
    await screen.findByRole("dialog", { name: "Run “Write notes”" }),
  );
  fireEvent.click(await dialog.findByRole("button", { name: "Add agent" }));
  fireEvent.change(await dialog.findByLabelText("Agent"), {
    target: { value: "a1" },
  });
  expect(await dialog.findByRole("radio", { name: "None" })).toBeChecked();
  expect(dialog.queryByText("Explore implementation options.")).toBeNull();
});

it("wires the picker into the session board dialog, keeps retry launch IDs and resets on a new launch", async () => {
  const launches: components["schemas"]["ProjectBoardCardRunCreateV2"][] = [];
  panelSetup(async (request, url) => {
    if (isRunPost(request, url)) {
      launches.push(await request.json());
      return Response.json(
        { title: "Temporarily unavailable", code: "server_error" },
        { status: 503 },
      );
    }
    return undefined;
  });
  const trigger = await screen.findByRole("button", { name: "Run" });
  fireEvent.click(trigger);
  let dialog = within(
    await screen.findByRole("dialog", { name: "Run “Write notes”" }),
  );
  expect(await dialog.findByLabelText("Agent")).toHaveValue("a1");
  await fillAndSelectSkill(dialog);
  const run = dialog.getByRole("button", { name: "Run" });
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(1));
  expect(launches[0]).toMatchObject({
    agent_id: "a1",
    skill_ref: "/!/openspec-explore",
  });
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(2));
  expect(launches[1]).toEqual(launches[0]);

  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  dialog = within(
    await screen.findByRole("dialog", { name: "Run “Write notes”" }),
  );
  expect(await dialog.findByRole("radio", { name: "None" })).toBeChecked();
  expect(dialog.queryByText("Explore implementation options.")).toBeNull();
});

it("explains a server-rejected selection, refreshes choices and lets the user clear it explicitly", async () => {
  const launches: components["schemas"]["ProjectBoardCardRunCreateV2"][] = [];
  let choices = [explorer, shared];
  panelSetup(async (request, url) => {
    if (url.pathname === skillsPath) return Response.json({ items: choices });
    if (isRunPost(request, url)) {
      launches.push(await request.json());
      if (launches.length === 1) {
        choices = [shared];
        return Response.json(
          {
            type: "https://aodev.dev/problems/board-run-skill-unavailable",
            title: "Requested Skill unavailable",
            status: 409,
            code: "board_run_skill_unavailable",
            detail: "The requested Skill is no longer attached.",
          },
          {
            status: 409,
            headers: { "Content-Type": "application/problem+json" },
          },
        );
      }
      return Response.json(
        {
          launch_id: "launch-ok",
          session_id: "session-ok",
          task_type: "task",
          turn_id: "turn-ok",
          worker_id: "worker-ok",
        },
        { status: 201 },
      );
    }
    return undefined;
  });
  fireEvent.click(await screen.findByRole("button", { name: "Run" }));
  const dialog = within(
    await screen.findByRole("dialog", { name: "Run “Write notes”" }),
  );
  await fillAndSelectSkill(dialog);
  fireEvent.click(dialog.getByRole("button", { name: "Run" }));
  await waitFor(() => expect(launches).toHaveLength(1));
  expect(await dialog.findByText("Requested Skill unavailable")).toBeVisible();
  expect(
    await dialog.findByText(
      /The requested Skill “openspec-explore” is no longer available/,
    ),
  ).toBeVisible();
  expect(dialog.getByRole("button", { name: "Run" })).toBeDisabled();
  expect(launches).toHaveLength(1);
  fireEvent.click(dialog.getByRole("radio", { name: "None" }));
  expect(dialog.getByRole("radio", { name: "None" })).toBeChecked();
  await waitFor(() =>
    expect(dialog.getByRole("button", { name: "Run" })).toBeEnabled(),
  );
  fireEvent.click(dialog.getByRole("button", { name: "Run" }));
  await waitFor(() => expect(launches).toHaveLength(2));
  expect(launches[1]).not.toHaveProperty("skill_ref");
});

const historyRuns: components["schemas"]["ProjectBoardCardRunHistory"]["items"] =
  [
    {
      launch_id: "launch-a",
      session_id: "sess-a",
      task_type: "task",
      created_at: "2026-12-27T12:00:00Z",
      available: true,
      title: "Alpha launch",
      skill_ref: "/w/p/Alpha",
      skill_name: "Alpha",
    },
    {
      launch_id: "launch-b",
      session_id: "sess-b",
      task_type: "task",
      created_at: "2026-12-27T11:00:00Z",
      available: true,
      title: "Beta launch",
      skill_ref: "/!/Beta",
      skill_name: "Beta",
    },
    {
      launch_id: "launch-plain",
      session_id: "sess-plain",
      task_type: "task",
      created_at: "2026-12-27T10:00:00Z",
      available: true,
      title: "Plain launch",
    },
  ];
const historyResults: components["schemas"]["ProjectBoardCardResult"][] = [
  {
    id: "res-a",
    launch_id: "launch-a",
    created_at: "2026-12-27T12:30:00Z",
    outcome: "completed",
    summary: "Alpha done",
    session_id: "sess-a",
    session_available: true,
    skill_ref: "/w/p/Alpha",
    skill_name: "Alpha",
  },
  {
    id: "res-b",
    launch_id: "launch-b",
    created_at: "2026-12-27T11:30:00Z",
    outcome: "failed",
    summary: "Beta failed",
    session_id: "sess-b",
    session_available: true,
    skill_ref: "/!/Beta",
    skill_name: "Beta",
  },
  {
    id: "res-plain",
    created_at: "2026-12-27T10:30:00Z",
    outcome: "cancelled",
    summary: "Plain stopped",
    session_id: "sess-plain",
    session_available: true,
  },
];

function historyBoard(): BoardSnapshot {
  return {
    ...baseBoard,
    cards: [{ ...baseBoard.cards[0], result_count: 3 }],
  };
}

function itemContaining(region: HTMLElement, text: string): HTMLElement {
  const item = within(region)
    .getAllByRole("listitem")
    .find((element) => element.textContent?.includes(text));
  if (!item) throw new Error(`Missing list item containing ${text}`);
  return item;
}

function expectRequestedSkill(
  item: HTMLElement,
  name: string,
  reference: string,
) {
  const record = item.querySelector(".board-requested-skill");
  expect(record?.tagName).toBe("DETAILS");
  expect(record).toHaveTextContent(`Requested Skill: ${name}`);
  const summary = record?.querySelector("summary");
  expect(summary).toHaveTextContent(`Requested Skill: ${name}`);
  expect(summary).toBeVisible();
  const referenceNode = within(record as HTMLElement).getByText(reference);
  expect(referenceNode.tagName).toBe("CODE");
}

async function assertHistoryView(kind: "project" | "session") {
  const board = historyBoard();
  const handler = (request: Request, url: URL): Response | undefined => {
    if (url.pathname === boardPath && request.method === "GET")
      return Response.json(board);
    if (url.pathname === `${boardPath}/cards/card` && request.method === "GET")
      return Response.json(board.cards[0]);
    if (
      url.pathname === `${boardPath}/cards/card/runs` &&
      request.method === "GET"
    )
      return Response.json({ items: historyRuns });
    if (
      url.pathname === `${boardPath}/cards/card/results` &&
      request.method === "GET"
    )
      return Response.json({ items: historyResults, next_cursor: null });
    return undefined;
  };
  if (kind === "project") projectSetup(handler);
  else panelSetup(handler);

  const heading = await screen.findByRole("heading", { name: "Write notes" });
  const article = heading.closest("article") as HTMLElement;
  if (kind === "project") {
    const user = userEvent.setup();
    await user.click(
      within(article).getByRole("button", {
        name: "More actions Write notes",
      }),
    );
    await user.click(screen.getByRole("menuitem", { name: "Previous runs" }));
  }
  const history = await within(article).findByRole("region", {
    name: "Previous runs",
  });
  await waitFor(() =>
    expect(
      within(history).getByRole("link", { name: /Alpha launch/ }),
    ).toBeVisible(),
  );
  expectRequestedSkill(
    itemContaining(history, "Alpha launch"),
    "Alpha",
    "/w/p/Alpha",
  );
  expectRequestedSkill(
    itemContaining(history, "Beta launch"),
    "Beta",
    "/!/Beta",
  );
  const plainRun = itemContaining(history, "Plain launch");
  expect(plainRun.querySelector(".board-requested-skill")).toBeNull();
  expect(plainRun).not.toHaveTextContent("Requested Skill");

  fireEvent.click(within(article).getByRole("button", { name: "Results (3)" }));
  expect(await within(article).findByText("Alpha done")).toBeVisible();
  const results = within(article)
    .getByText("Alpha done")
    .closest("ul") as HTMLElement;
  expectRequestedSkill(
    itemContaining(results, "Alpha done"),
    "Alpha",
    "/w/p/Alpha",
  );
  expectRequestedSkill(
    itemContaining(results, "Beta failed"),
    "Beta",
    "/!/Beta",
  );
  const plainResult = itemContaining(results, "Plain stopped");
  expect(plainResult.querySelector(".board-requested-skill")).toBeNull();
  expect(plainResult).not.toHaveTextContent("Requested Skill");
  expect(plainResult).toHaveTextContent("Cancelled");
}

it("shows the captured requested Skill in project view run and result history with reference disclosure", async () => {
  await assertHistoryView("project");
});

it("shows the captured requested Skill in session view run and result history with reference disclosure", async () => {
  await assertHistoryView("session");
});
