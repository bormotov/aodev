// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import {
  focusManager,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import {
  act,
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
import type {
  BoardCard,
  BoardCardResult,
  BoardSnapshot,
  BoardWorker,
} from "./boardPresentation";
import { ProjectBoardView } from "./ProjectBoardView";

const project = {
  id: "p",
  workspace_id: "w",
  name: "Atlas",
  directory: null,
  board_enabled: true,
};
const baseUrl = "https://example.test/v1";
const boardPath = "/v1/workspaces/w/projects/p/board";
const cardPath = `${boardPath}/cards/card`;
const detailPath = "/v1/workspaces/w/projects/p";
const projectId = project.id;
const workspaceId = project.workspace_id;
const sessionId = "session-1";

const connection = (
  capabilities: string[] = ["project-kanban-board", "task-result-history"],
): ConnectionInfo => ({
  baseUrl,
  token: "",
  version: "1.0",
  implementation: "test",
  capabilities,
  active_workspace_id: workspaceId,
});

const author = (kind = "human", id = "human-1") => ({ kind, id });

const humanWorker: BoardWorker = {
  id: "worker-human",
  origin: "take",
  started_at: "2026-12-27T13:00:00Z",
  actor: author(),
  scenario_controlled: false,
};

const groupWorker: BoardWorker = {
  id: "worker-group",
  origin: "run",
  started_at: "2026-12-27T14:00:00Z",
  actor: author("human", "starter"),
  roster: [
    { membership_id: "m1", agent_id: "a1", name: "First" },
    { membership_id: "m2", agent_id: "a1", name: "Second" },
    { membership_id: "m3", agent_id: "a2", name: "Third" },
  ],
  session_id: sessionId,
  session_available: true,
  launch_id: "launch-1",
  scenario_controlled: false,
};

const scenarioWorker: BoardWorker = {
  id: "worker-scenario",
  origin: "run",
  started_at: "2026-12-27T15:00:00Z",
  actor: author(),
  session_id: "session-scenario",
  session_available: false,
  launch_id: "launch-scenario",
  scenario_controlled: true,
};

const makeCard = (patch: Partial<BoardCard> = {}): BoardCard => ({
  id: "card",
  column_id: "doing",
  title: "Write notes",
  description: "For Friday",
  taker: null,
  task_type: "task",
  active_workers: [],
  result_count: 0,
  ...patch,
});

const makeBoard = (cards: BoardCard[]): BoardSnapshot => ({
  project_id: projectId,
  columns: [
    { id: "back", role: "backlog", label: "Backlog" },
    { id: "doing", role: "in_progress", label: "Building" },
    { id: "done", role: "done", label: "Done" },
  ],
  cards,
  transitions: [
    {
      source_column_id: "back",
      action: "take",
      destination_column_id: "doing",
    },
    {
      source_column_id: "doing",
      action: "finish",
      destination_column_id: "done",
    },
  ],
});

const result = (patch: Partial<BoardCardResult> = {}): BoardCardResult => ({
  id: "result-1",
  created_at: "2026-12-27T14:00:00Z",
  outcome: "completed",
  summary: "Finished the work.",
  ...patch,
});

const jsonProblem = (
  status: number,
  code: string,
  detail: string,
  title = "Request failed",
) =>
  Response.json(
    { status, code, detail, title },
    { status, headers: { "Content-Type": "application/problem+json" } },
  );

function setupProject(
  board: BoardSnapshot,
  handler: (
    request: Request,
    url: URL,
  ) => Response | Promise<Response | undefined> | undefined,
  capabilities: string[] = ["project-kanban-board", "task-result-history"],
  options: { cardId?: string } = {},
) {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const handled = await handler(request, url);
    if (handled) return handled;
    if (request.method === "GET" && url.pathname === boardPath)
      return Response.json(board);
    return Response.json({}, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <ProjectBoardView
        api={createApi(baseUrl, "", () => {})}
        connection={connection(
          capabilities.includes("projects")
            ? capabilities
            : ["projects", ...capabilities],
        )}
        project={project}
        cardId={options.cardId}
      />
    </QueryClientProvider>,
  );
  return { fetch, cache };
}

function setupPanel(
  board: BoardSnapshot,
  handler: (
    request: Request,
    url: URL,
  ) => Response | Promise<Response | undefined> | undefined,
  capabilities: string[] = ["project-kanban-board", "task-result-history"],
  options: {
    cardId?: string;
    session?: Partial<components["schemas"]["Session"]>;
  } = {},
) {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === detailPath)
      return Response.json(project);
    const handled = await handler(request, url);
    if (handled) return handled;
    if (request.method === "GET" && url.pathname === boardPath)
      return Response.json(board);
    return Response.json({}, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <BoardTab
        connection={connection(
          capabilities.includes("projects")
            ? capabilities
            : ["projects", ...capabilities],
        )}
        onUnauthorized={() => {}}
        workspaceId={workspaceId}
        projectId={projectId}
        projectName={project.name}
        cardId={options.cardId}
        cardHref={(id) => `#/sessions/s1/panel/board/cards/${id}`}
        boardHref="#/sessions/s1/panel/board"
        session={
          {
            id: "s1",
            project_id: projectId,
            session_participants: [{ kind: "user", id: "human-1" }],
            active_turn_id: null,
            waiting_for_user: false,
            ...options.session,
          } as components["schemas"]["Session"]
        }
        sessionHref={(id) => `#/sessions/${id}`}
      />
    </QueryClientProvider>,
  );
  return { fetch, cache };
}

afterEach(() => {
  cleanup();
  focusManager.setFocused(undefined);
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "#/");
});

it("keeps legacy direct Finish and infers no worker, history or stalled state without the capability", async () => {
  const board = makeBoard([
    makeCard({
      id: "legacy",
      title: "Legacy work",
      taker: author("agent", "helper"),
    }),
  ]);
  delete board.cards[0].active_workers;
  delete board.cards[0].result_count;
  let finished = false;
  const { fetch } = setupProject(
    board,
    (request, url) => {
      if (
        request.method === "POST" &&
        url.pathname === `${boardPath}/cards/legacy/finish`
      ) {
        finished = true;
        board.cards[0].column_id = "done";
        return Response.json(board.cards[0]);
      }
      return undefined;
    },
    ["project-kanban-board"],
  );
  const card = await screen.findByRole("article");
  expect(within(card).queryByText("No active workers")).toBeNull();
  expect(within(card).queryByRole("button", { name: /Results/ })).toBeNull();
  expect(within(card).queryByText(/active worker/)).toBeNull();
  fireEvent.click(within(card).getByRole("button", { name: "Finish" }));
  await waitFor(() => expect(finished).toBe(true));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(
    fetch.mock.calls.some(([request]) => request.url.includes("/results")),
  ).toBe(false);
});

it("renders active workers, group rosters, stalled warnings and historical takers on the full board", async () => {
  const board = makeBoard([
    makeCard({
      id: "stalled",
      title: "Stalled work",
      active_workers: [],
      result_count: 2,
    }),
    makeCard({
      id: "parallel",
      title: "Parallel work",
      active_workers: [humanWorker, groupWorker],
      taker: author("agent", "historical"),
    }),
    makeCard({
      id: "scenario",
      title: "Scenario work",
      active_workers: [scenarioWorker],
    }),
    makeCard({
      id: "backlog",
      title: "Backlog item",
      column_id: "back",
      active_workers: [],
    }),
    makeCard({
      id: "done",
      title: "Done item",
      column_id: "done",
      active_workers: [],
    }),
  ]);
  setupProject(board, () => undefined);
  const stalled = await screen.findByRole("article", { name: "Stalled work" });
  expect(within(stalled).getByRole("alert")).toHaveTextContent(
    "No active workers",
  );
  expect(within(stalled).queryByRole("button", { name: "Finish" })).toBeNull();
  expect(within(stalled).getByRole("button", { name: "Take" })).toBeEnabled();
  expect(
    within(stalled).getByRole("button", { name: "Results (2)" }),
  ).toBeVisible();

  const parallel = screen.getByRole("article", { name: "Parallel work" });
  expect(within(parallel).queryByRole("alert")).toBeNull();
  const toggle = within(parallel).getByRole("button", {
    name: "2 active workers",
  });
  expect(toggle.querySelector(".board-worker-count")).toHaveTextContent("2");
  expect(within(parallel).getByText("First taken by agent")).toBeVisible();
  expect(within(parallel).getByRole("button", { name: "Finish" })).toHaveClass(
    "btn-primary",
  );
  fireEvent.click(toggle);
  const workers = within(parallel).getByRole("region", {
    name: "Active workers",
  });
  const rows = within(workers).getAllByRole("listitem");
  expect(rows).toHaveLength(2);
  expect(rows[0]).toHaveTextContent("Human human-1");
  expect(rows[0]).toHaveTextContent("Take");
  expect(rows[0]).toHaveTextContent("12/27/2026");
  expect(rows[1]).toHaveTextContent("First, Second, Third");
  expect(rows[1]).toHaveTextContent("Run");
  expect(rows[1]).toHaveTextContent("Started by Human starter");
  expect(
    within(rows[1]).getByRole("link", { name: "Open chat" }),
  ).toHaveAttribute("href", "#/sessions/session-1");
  expect(rows[1]).not.toHaveTextContent("Human human-1");
  expect(workers).not.toHaveTextContent("Scenario work");

  const scenario = screen.getByRole("article", { name: "Scenario work" });
  expect(within(scenario).queryByRole("alert")).toBeNull();
  expect(within(scenario).queryByRole("button", { name: "Finish" })).toBeNull();
  expect(
    within(scenario).getByRole("button", { name: /1 active worker/ }),
  ).toBeVisible();

  for (const title of ["Backlog item", "Done item"]) {
    expect(
      within(screen.getByRole("article", { name: title })).queryByText(
        "No active workers",
      ),
    ).toBeNull();
  }
});

it("shows roster names instead of raw agent ids for workers", async () => {
  const agentId = "f3bf0e351d0c4a00b12a256ac73d99de";
  const agentWorker: BoardWorker = {
    id: "worker-agent",
    origin: "agent_take",
    started_at: "2026-12-27T16:00:00Z",
    actor: author("agent", agentId),
    roster: [{ membership_id: "m1", agent_id: agentId, name: "Helper" }],
    session_id: sessionId,
    session_available: true,
    scenario_controlled: false,
  };
  setupProject(
    makeBoard([makeCard({ active_workers: [agentWorker] })]),
    () => undefined,
  );
  fireEvent.click(
    await screen.findByRole("button", { name: /Working on: Helper/ }),
  );
  const workers = screen.getByRole("region", { name: "Active workers" });
  expect(workers).toHaveTextContent("Helper");
  expect(workers).toHaveTextContent("Agent take");
  expect(workers).not.toHaveTextContent(agentId);
});

it("shows the same workers, stall warning and shared Finish dialog on the compact board", async () => {
  const board = makeBoard([
    makeCard({
      id: "beam",
      title: "Agent work",
      active_workers: [
        {
          ...groupWorker,
          roster: [{ membership_id: "m1", agent_id: "a1", name: "Beam" }],
        },
      ],
      taker: author("agent", "historical"),
    }),
    makeCard({
      id: "stalled",
      title: "Stalled work",
      active_workers: [],
      result_count: 1,
    }),
    makeCard({
      id: "parallel",
      title: "Parallel work",
      active_workers: [humanWorker, groupWorker],
    }),
  ]);
  setupPanel(board, (request, url) => {
    if (
      request.method === "GET" &&
      url.pathname === `${boardPath}/cards/stalled/results`
    )
      return Response.json({
        items: [result({ summary: "Compact history entry" })],
        next_cursor: null,
      });
    return undefined;
  });
  await screen.findByRole("heading", { name: "Atlas board" });
  const beam = screen.getByRole("button", { name: /Working on: Beam/ });
  expect(beam).toBeVisible();
  expect(screen.getByText("First taken by agent")).toBeVisible();
  await userEvent.click(beam);
  expect(screen.getByText("Started by Human starter")).toBeVisible();
  expect(screen.getByText("No active workers")).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent("No active workers");
  fireEvent.click(screen.getByRole("button", { name: "2 active workers" }));
  expect(screen.getByText(/First, Second, Third/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Results (1)" }));
  expect(await screen.findByText("Compact history entry")).toBeVisible();
  const finish = screen.getAllByRole("button", { name: "Finish" });
  expect(finish[0]).toHaveClass("btn-primary");
  fireEvent.click(finish[1]);
  expect(
    await screen.findByRole("dialog", { name: "Finish “Parallel work”" }),
  ).toBeVisible();
});

it("distinguishes matching Finish labels and preserves the exact keyboard-selected worker", async () => {
  const first = { ...groupWorker, id: "worker-identical-a" };
  const second = {
    ...groupWorker,
    id: "worker-identical-b",
    session_id: "unavailable",
    session_available: false,
  };
  setupProject(
    makeBoard([makeCard({ active_workers: [first, second, scenarioWorker] })]),
    () => undefined,
  );
  const card = await screen.findByRole("article", { name: "Write notes" });
  await userEvent.click(within(card).getByRole("button", { name: "Finish" }));
  const dialog = within(await screen.findByRole("dialog"));
  const radios = dialog.getAllByRole("radio");
  expect(radios).toHaveLength(2);
  expect(radios[0]).not.toBeChecked();
  expect(radios[1]).not.toBeChecked();
  expect(radios[0]).toHaveAccessibleName(
    /Run.*12\/27\/2026.*Worker worker-identical-a/,
  );
  expect(radios[1]).toHaveAccessibleName(
    /Run.*12\/27\/2026.*Worker worker-identical-b/,
  );
  expect(dialog.getByRole("link", { name: "Open chat" })).toHaveAttribute(
    "href",
    "#/sessions/session-1",
  );
  expect(
    dialog.getByText(/conversation unavailable|chat unavailable/i),
  ).toBeVisible();
  radios[1].focus();
  await userEvent.keyboard(" ");
  expect(radios[1]).toBeChecked();
  expect(radios[1]).toHaveAttribute("value", second.id);
});

it("requires an explicit Finish target and summary, protects duplicate clicks and reuses a retry key", async () => {
  const board = makeBoard([
    makeCard({
      title: "Finish me",
      active_workers: [humanWorker, groupWorker, scenarioWorker],
    }),
  ]);
  let releaseFirst: ((response: Response) => void) | undefined;
  const requests: components["schemas"]["ProjectBoardFinishInput"][] = [];
  setupProject(board, async (request, url) => {
    if (
      request.method === "POST" &&
      url.pathname === "/v2/workspaces/w/projects/p/board/cards/card/finish"
    ) {
      const body =
        (await request.json()) as components["schemas"]["ProjectBoardFinishInput"];
      requests.push(body);
      if (requests.length === 1) {
        return new Promise<Response>((resolve) => {
          releaseFirst = resolve;
        });
      }
      board.cards[0] = makeCard({
        title: "Finish me",
        column_id: "done",
        active_workers: [],
        result_count: 1,
      });
      return Response.json({
        card: board.cards[0],
        result: result({
          summary: body.summary,
          author: author(),
          worker: humanWorker,
        }),
      });
    }
    if (request.method === "GET" && url.pathname === cardPath)
      return Response.json(board.cards[0]);
    return undefined;
  });
  const card = await screen.findByRole("article", { name: "Finish me" });
  const opener = within(card).getByRole("button", { name: "Finish" });
  fireEvent.click(opener);
  const dialog = await screen.findByRole("dialog", {
    name: "Finish “Finish me”",
  });
  const modal = within(dialog);
  expect(modal.getByRole("button", { name: "Cancel" })).toHaveFocus();
  const finish = modal.getByRole("button", { name: "Finish" });
  const actions = within(dialog.querySelector(".final-actions") as HTMLElement);
  expect(
    actions.getAllByRole("button").map((button) => button.textContent),
  ).toEqual(["Finish", "Cancel"]);
  expect(
    modal.getByRole("button", { name: "Cancel" }).parentElement?.className,
  ).toBe("action-opt-out");
  expect(modal.getAllByRole("radio")).toHaveLength(2);
  expect(finish).toBeDisabled();
  fireEvent.change(modal.getByLabelText("Result"), {
    target: { value: "   \n  " },
  });
  expect(finish).toBeDisabled();
  const target = modal.getByRole("radio", { name: /Human human-1/ });
  fireEvent.click(target);
  expect(finish).toBeDisabled();
  fireEvent.change(modal.getByLabelText("Result"), {
    target: { value: "  Did the work.  " },
  });
  expect(finish).toBeEnabled();
  fireEvent.click(finish);
  fireEvent.click(finish);
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].worker_id).toBe(humanWorker.id);
  expect(requests[0].summary).toBe("Did the work.");
  expect(requests[0].request_id).toMatch(/^[a-f0-9]+$/);

  await act(async () => {
    releaseFirst?.(
      Response.json(
        { title: "Temporary error", code: "server_error", status: 503 },
        { status: 503 },
      ),
    );
  });
  expect(await modal.findByRole("alert")).toBeVisible();
  expect(modal.getByLabelText("Result")).toHaveValue("  Did the work.  ");
  await waitFor(() => expect(finish).toBeEnabled());
  fireEvent.click(finish);
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1].request_id).toBe(requests[0].request_id);
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  expect(
    await screen.findByText("Finish me", { selector: "h3" }),
  ).toBeInTheDocument();
});

it("dismisses Finish without writing and restores focus to its opener", async () => {
  const board = makeBoard([makeCard({ active_workers: [humanWorker] })]);
  const posts: string[] = [];
  setupProject(board, (request, url) => {
    if (request.method === "POST") {
      posts.push(url.pathname);
      return Response.json({});
    }
    return undefined;
  });
  const card = await screen.findByRole("article", { name: "Write notes" });
  const opener = within(card).getByRole("button", { name: "Finish" });
  opener.focus();
  fireEvent.click(opener);
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
  expect(within(dialog).getByRole("radio")).toBeChecked();
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  expect(opener).toHaveFocus();
  expect(posts).toHaveLength(0);
});

it("keeps the summary on a Finish conflict and never auto-selects another worker", async () => {
  const agentWorker: BoardWorker = {
    ...humanWorker,
    id: "worker-agent",
    origin: "agent_take",
    actor: author("agent", "helper"),
  };
  const board = makeBoard([
    makeCard({ active_workers: [humanWorker, agentWorker] }),
  ]);
  const requests: components["schemas"]["ProjectBoardFinishInput"][] = [];
  setupProject(board, async (request, url) => {
    if (
      request.method === "POST" &&
      url.pathname === "/v2/workspaces/w/projects/p/board/cards/card/finish"
    ) {
      const body =
        (await request.json()) as components["schemas"]["ProjectBoardFinishInput"];
      requests.push(body);
      if (requests.length === 1) {
        board.cards[0] = makeCard({
          active_workers: [agentWorker],
          result_count: 1,
        });
        return jsonProblem(
          409,
          "board_worker_conflict",
          "Worker is unavailable",
          "Worker unavailable",
        );
      }
      board.cards[0] = makeCard({
        column_id: "done",
        active_workers: [],
        result_count: 2,
      });
      return Response.json({
        card: board.cards[0],
        result: result({ summary: body.summary, worker: agentWorker }),
      });
    }
    if (request.method === "GET" && url.pathname === cardPath)
      return Response.json(board.cards[0]);
    return undefined;
  });
  const card = await screen.findByRole("article", { name: "Write notes" });
  fireEvent.click(within(card).getByRole("button", { name: "Finish" }));
  const dialog = await screen.findByRole("dialog");
  const modal = within(dialog);
  fireEvent.click(modal.getByRole("radio", { name: /Human human-1/ }));
  fireEvent.change(modal.getByLabelText("Result"), {
    target: { value: "Keep this text" },
  });
  fireEvent.click(modal.getByRole("button", { name: "Finish" }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(await modal.findByRole("alert")).toHaveTextContent(
    "Your text was kept",
  );
  expect(modal.getByLabelText("Result")).toHaveValue("Keep this text");
  expect(modal.queryByRole("radio", { name: /Human human-1/ })).toBeNull();
  const remaining = modal.getByRole("radio", { name: /Agent helper/ });
  expect(remaining).not.toBeChecked();
  expect(modal.getByRole("button", { name: "Finish" })).toBeDisabled();
  fireEvent.click(remaining);
  fireEvent.click(modal.getByRole("button", { name: "Finish" }));
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1].worker_id).toBe(agentWorker.id);
  expect(requests[1].summary).toBe("Keep this text");
  expect(requests[1].request_id).not.toBe(requests[0].request_id);
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
});

it("sends versioned Take requests with a stable retry key and fresh successful IDs", async () => {
  const board = makeBoard([
    makeCard({
      id: "card",
      column_id: "back",
      title: "Backlog card",
      active_workers: [],
    }),
  ]);
  const takes: components["schemas"]["ProjectBoardTakeInput"][] = [];
  const paths: string[] = [];
  setupProject(board, async (request, url) => {
    if (request.method === "POST") {
      paths.push(url.pathname);
      if (
        url.pathname === "/v2/workspaces/w/projects/p/board/cards/card/take"
      ) {
        const body =
          (await request.json()) as components["schemas"]["ProjectBoardTakeInput"];
        takes.push(body);
        if (takes.length === 1) return Response.json({}, { status: 503 });
        const workers =
          takes.length === 2
            ? [humanWorker]
            : [humanWorker, { ...humanWorker, id: "worker-2" }];
        board.cards[0] = makeCard({
          id: "card",
          column_id: "doing",
          title: "Backlog card",
          active_workers: workers,
          taker: author(),
        });
        return Response.json({
          card: board.cards[0],
          worker: workers.at(-1),
        });
      }
    }
    return undefined;
  });
  const card = () =>
    within(screen.getByRole("article", { name: "Backlog card" }));
  await screen.findByRole("article", { name: "Backlog card" });
  const take = card().getByRole("button", { name: "Take" });
  fireEvent.click(take);
  await waitFor(() => expect(takes).toHaveLength(1));
  await waitFor(() => expect(take).toBeEnabled());
  fireEvent.click(take);
  await waitFor(() => expect(takes).toHaveLength(2));
  await waitFor(() =>
    expect(
      card().getByRole("button", { name: /1 active worker/ }),
    ).toBeVisible(),
  );
  expect(takes[1].request_id).toBe(takes[0].request_id);
  fireEvent.click(card().getByRole("button", { name: "Take" }));
  await waitFor(() => expect(takes).toHaveLength(3));
  expect(takes[2].request_id).not.toBe(takes[0].request_id);
  expect(paths).toEqual([
    "/v2/workspaces/w/projects/p/board/cards/card/take",
    "/v2/workspaces/w/projects/p/board/cards/card/take",
    "/v2/workspaces/w/projects/p/board/cards/card/take",
  ]);
});

it("explains a retired v1 workflow route actionably", async () => {
  const board = makeBoard([
    makeCard({ id: "card", column_id: "back", title: "Old client" }),
  ]);
  setupProject(
    board,
    (request, url) => {
      if (request.method === "POST" && url.pathname === `${cardPath}/take`)
        return jsonProblem(
          410,
          "board_workflow_version_retired",
          "Use POST /v2/workspaces/w/projects/p/board/cards/card/take.",
          "Board workflow version retired",
        );
      return undefined;
    },
    ["project-kanban-board"],
  );
  const card = await screen.findByRole("article", { name: "Old client" });
  fireEvent.click(within(card).getByRole("button", { name: "Take" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("updated board workflow");
  expect(alert).toHaveTextContent("Sign in again");
  expect(alert).toHaveTextContent(
    "Use POST /v2/workspaces/w/projects/p/board/cards/card/take.",
  );
});

it("uses the v2 Run route when the workflow capability is present", async () => {
  const board = makeBoard([
    makeCard({ id: "card", title: "Run me", column_id: "back" }),
  ]);
  const runs: unknown[] = [];
  setupProject(
    board,
    async (request, url) => {
      if (request.method === "GET" && url.pathname === "/v1/agents")
        return Response.json({
          items: [{ id: "agent-1", name: "Writer", archived: false }],
          next_cursor: null,
        });
      if (
        request.method === "POST" &&
        url.pathname === "/v2/workspaces/w/projects/p/board/cards/card/runs"
      ) {
        runs.push(await request.json());
        return Response.json(
          {
            launch_id: "launch-run",
            session_id: "run-session",
            task_type: "task",
            turn_id: "turn-1",
            worker_id: "worker-run",
          },
          { status: 201 },
        );
      }
      return undefined;
    },
    ["project-kanban-board", "task-result-history", "project-board-runs"],
  );
  const card = await screen.findByRole("article", { name: "Run me" });
  await userEvent.click(within(card).getByRole("button", { name: "Run" }));
  const dialog = await screen.findByRole("dialog", {
    name: "Run “Run me”",
  });
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Add agent" }),
  );
  await userEvent.click(within(dialog).getByRole("button", { name: "Run" }));
  await waitFor(() => expect(runs).toHaveLength(1));
  expect(runs[0]).toMatchObject({
    task_type: "task",
    agent_id: "agent-1",
  });
  await waitFor(() =>
    expect(window.location.hash).toBe("#/sessions/run-session"),
  );
});

it("expands newest-first results with pagination, attribution, documents and unavailable sources", async () => {
  const board = makeBoard([
    makeCard({
      id: "card",
      title: "History card",
      active_workers: [],
      result_count: 3,
    }),
  ]);
  const resultsPath = `${cardPath}/results`;
  let releasePage: ((response: Response) => void) | undefined;
  const requests: string[] = [];
  setupProject(board, async (request, url) => {
    if (request.method === "GET" && url.pathname === resultsPath) {
      requests.push(url.search);
      const cursor = url.searchParams.get("cursor");
      if (!cursor) {
        return new Promise<Response>((resolve) => {
          releasePage = resolve;
        });
      }
      return Response.json({
        items: [
          result({
            id: "result-1",
            outcome: "failed",
            summary: "Older failure",
            session_id: "missing-session",
            session_available: false,
          }),
        ],
        next_cursor: null,
      });
    }
    if (
      request.method === "GET" &&
      url.pathname === `${boardPath}/results/result-3`
    )
      return jsonProblem(
        404,
        "project_board_result_not_found",
        "Result unavailable",
      );
    if (request.method === "GET" && url.pathname === cardPath)
      return Response.json(board.cards[0]);
    return undefined;
  });
  await screen.findByRole("article", { name: "History card" });
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Results (3)" }));
  expect(await screen.findByText("Loading results…")).toBeVisible();
  expect(requests).toHaveLength(1);
  await act(async () => {
    releasePage?.(
      Response.json({
        items: [
          result({
            id: "result-3",
            summary: "Newest summary\nwith a second line.",
            author: author("human", "reviewer"),
            document: { id: "result-3", kind: "ideas" },
            session_id: sessionId,
            session_available: false,
            worker: {
              ...humanWorker,
              session_id: "worker-session",
              session_available: false,
            },
          }),
          result({
            id: "result-2",
            outcome: "cancelled",
            created_at: "2026-12-27T13:00:00Z",
            summary: "Stopped work",
            session_id: sessionId,
            session_available: true,
          }),
          result({
            id: "legacy",
            outcome: "completed",
            created_at: "2026-12-27T12:00:00Z",
            summary: undefined,
            document: { id: "legacy", kind: "review" },
          }),
        ],
        next_cursor: "next-page",
      }),
    );
  });
  const resultItems = () =>
    screen
      .getAllByRole("listitem")
      .filter((item) => item.classList.contains("board-result-item"));
  await waitFor(() => expect(resultItems()).toHaveLength(3));
  const results = resultItems();
  expect(results[0]).toHaveTextContent("Completed");
  expect(results[0]).toHaveTextContent("By Human reviewer");
  expect(results[0]).toHaveTextContent("Worked on by Human human-1 · Take");
  expect(results[0].querySelector(".board-result-summary")?.textContent).toBe(
    "Newest summary\nwith a second line.",
  );
  expect(results[0]).toHaveTextContent("Ideas document");
  expect(results[0]).toHaveTextContent("Chat unavailable");
  expect(
    within(results[0]).queryByRole("link", { name: "Open conversation" }),
  ).toBeNull();
  expect(results[1]).toHaveTextContent("Cancelled");
  expect(results[1]).toHaveTextContent("Stopped work");
  expect(
    within(results[1]).getByRole("link", { name: "Open conversation" }),
  ).toHaveAttribute("href", "#/sessions/session-1");
  expect(results[2]).toHaveTextContent("Completed");
  expect(results[2]).not.toHaveTextContent("undefined");
  expect(results[2]).toHaveTextContent("Review document");

  fireEvent.click(within(results[0]).getByText("Ideas document"));
  expect(await screen.findByText("Result unavailable")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Load more results" }));
  await waitFor(() =>
    expect(
      screen
        .getAllByRole("listitem")
        .filter((item) => item.classList.contains("board-result-item")),
    ).toHaveLength(4),
  );
  expect(screen.getByText("Older failure")).toBeVisible();
  expect(screen.getByText("Failed")).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "Load more results" }),
  ).toBeNull();
  expect(screen.getAllByText("Chat unavailable").length).toBeGreaterThanOrEqual(
    2,
  );
  expect(requests[1]).toContain("cursor=");
});

it("shows loading, retry and empty states for results and refreshes them after Finish", async () => {
  const board = makeBoard([
    makeCard({
      id: "card",
      title: "Live results",
      active_workers: [humanWorker, groupWorker],
    }),
  ]);
  const resultsPath = `${cardPath}/results`;
  let resultCalls = 0;
  let completed = false;
  setupProject(board, async (request, url) => {
    if (request.method === "GET" && url.pathname === resultsPath) {
      resultCalls += 1;
      if (resultCalls === 1)
        return jsonProblem(503, "server_error", "Temporarily unavailable");
      return Response.json({
        items: completed
          ? [
              result({
                id: "new-result",
                summary: "Fresh result",
                worker: humanWorker,
              }),
            ]
          : [],
        next_cursor: null,
      });
    }
    if (
      request.method === "POST" &&
      url.pathname === "/v2/workspaces/w/projects/p/board/cards/card/finish"
    ) {
      const body =
        (await request.json()) as components["schemas"]["ProjectBoardFinishInput"];
      completed = true;
      board.cards[0] = makeCard({
        title: "Live results",
        active_workers: [groupWorker],
        result_count: 1,
      });
      return Response.json({
        card: board.cards[0],
        result: result({
          id: "new-result",
          summary: body.summary,
          worker: {
            ...humanWorker,
            id: body.worker_id,
          },
        }),
      });
    }
    if (request.method === "GET" && url.pathname === cardPath)
      return Response.json(board.cards[0]);
    return undefined;
  });
  await screen.findByRole("article", { name: "Live results" });
  fireEvent.click(screen.getByRole("button", { name: "Results (0)" }));
  expect(await screen.findByText("Could not load results.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No results yet.")).toBeVisible();
  expect(resultCalls).toBe(2);

  fireEvent.click(screen.getByRole("button", { name: "Finish" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("radio", { name: /Human human-1/ }));
  fireEvent.change(within(dialog).getByLabelText("Result"), {
    target: { value: "Fresh summary" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Finish" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  expect(await screen.findByText("Fresh result")).toBeVisible();
  expect(resultCalls).toBeGreaterThanOrEqual(3);
  expect(screen.getByRole("button", { name: "Results (1)" })).toBeVisible();
});

it("keeps Results independent from linked sessions and previous run history", async () => {
  const board = makeBoard([
    makeCard({
      id: "card",
      title: "History card",
      active_workers: [],
      result_count: 1,
      linked_session_count: 1,
      linked_sessions: [
        {
          session_id: sessionId,
          available: true,
          latest_at: "2026-12-27T12:00:00Z",
          origins: ["take_into_chat"],
          title: "Linked chat",
          active_turn_id: null,
          waiting_for_user: false,
        },
      ],
      session_count: 1,
      recent_sessions: [
        {
          session_id: "launch-session",
          created_at: "2026-12-27T12:00:00Z",
          available: true,
          title: "Launch chat",
          active_turn_id: null,
          waiting_for_user: false,
        },
      ],
    }),
  ]);
  setupProject(
    board,
    (request, url) => {
      if (
        request.method === "GET" &&
        url.pathname === `${boardPath}/cards/card/results`
      )
        return Response.json({
          items: [result({ summary: "History stays visible" })],
          next_cursor: null,
        });
      if (
        request.method === "GET" &&
        url.pathname === `${boardPath}/cards/card/sessions`
      )
        return Response.json({
          items: [
            {
              ...board.cards[0].linked_sessions?.[0],
              events: [
                {
                  event_id: "event-1",
                  origin: "take_into_chat",
                  created_at: "2026-12-27T12:00:00Z",
                  message_id: "message-1",
                },
              ],
            },
          ],
          next_cursor: null,
        });
      if (
        request.method === "GET" &&
        url.pathname === `${boardPath}/cards/card/runs`
      )
        return Response.json({
          items: [
            {
              launch_id: "launch-1",
              session_id: "launch-session",
              task_type: "task",
              created_at: "2026-12-27T12:00:00Z",
              available: true,
              title: "Launch chat",
            },
          ],
        });
      return undefined;
    },
    [
      "project-kanban-board",
      "task-result-history",
      "task-session-links",
      "project-board-runs",
      "project-board-session-summaries",
    ],
  );
  const article = await screen.findByRole("article", {
    name: "History card",
  });
  fireEvent.click(within(article).getByRole("button", { name: "Results (1)" }));
  expect(await screen.findByText("History stays visible")).toBeVisible();
  await userEvent.click(
    within(article).getByRole("button", {
      name: "More actions History card",
    }),
  );
  await userEvent.click(
    await screen.findByRole("menuitem", { name: "Linked sessions" }),
  );
  const linked = await within(article).findByRole("region", {
    name: "Linked sessions",
  });
  expect(
    await within(linked).findByRole("link", { name: /Linked chat/ }),
  ).toBeVisible();
  await userEvent.click(
    within(article).getByRole("button", {
      name: "More actions History card",
    }),
  );
  await userEvent.click(
    await screen.findByRole("menuitem", { name: "Previous runs" }),
  );
  const runs = await within(article).findByRole("region", {
    name: "Previous runs",
  });
  expect(
    await within(runs).findByRole("link", { name: /Launch chat/ }),
  ).toBeVisible();
  expect(within(article).getByText("History stays visible")).toBeVisible();
});

it("refreshes visible workers and open results on focus", async () => {
  const board = makeBoard([
    makeCard({
      id: "card",
      title: "Fresh card",
      active_workers: [humanWorker],
      result_count: 1,
    }),
  ]);
  let refreshed = false;
  setupProject(board, (request, url) => {
    if (
      request.method === "GET" &&
      url.pathname === `${boardPath}/cards/card/results`
    )
      return Response.json({
        items: [
          result({
            summary: refreshed ? "After focus" : "Before focus",
          }),
        ],
        next_cursor: null,
      });
    return undefined;
  });
  const article = await screen.findByRole("article", { name: "Fresh card" });
  fireEvent.click(within(article).getByRole("button", { name: "Results (1)" }));
  expect(await screen.findByText("Before focus")).toBeVisible();
  refreshed = true;
  board.cards[0] = {
    ...board.cards[0],
    active_workers: [humanWorker, groupWorker],
  };
  fireEvent.focus(window);
  expect(await screen.findByText("After focus")).toBeVisible();
  expect(
    await within(article).findByRole("button", { name: "2 active workers" }),
  ).toBeVisible();
});

it("uses the v2 Take into chat route on a supporting compact board", async () => {
  const board = makeBoard([
    makeCard({ id: "card", title: "Into chat", column_id: "back" }),
  ]);
  const takes: components["schemas"]["TakeIntoChatInput"][] = [];
  setupPanel(
    board,
    async (request, url) => {
      if (
        request.method === "POST" &&
        url.pathname ===
          "/v2/workspaces/w/projects/p/board/cards/card/take-into-chat"
      ) {
        takes.push(await request.json());
        return Response.json(
          {
            id: "turn-1",
            session_id: "s1",
            status: "running",
            started_at: "2026-12-27T12:00:00Z",
            user_message_id: "message-1",
            worker_id: "worker-1",
          },
          { status: 202 },
        );
      }
      return undefined;
    },
    ["project-kanban-board", "task-result-history", "task-session-links"],
  );
  await screen.findByRole("heading", { name: "Atlas board" });
  fireEvent.click(screen.getByRole("button", { name: "Take into chat" }));
  await waitFor(() => expect(takes).toHaveLength(1));
  expect(takes[0]).toMatchObject({ session_id: "s1" });
  expect(takes[0].request_id).toMatch(/^[a-f0-9]+$/);
});
