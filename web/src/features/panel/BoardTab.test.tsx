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
import { afterEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { boardCardKey, boardKey } from "../projects/useProjectBoard";
import { BoardTab } from "./BoardTab";

type Board = components["schemas"]["ProjectBoard"];
type Card = components["schemas"]["ProjectBoardCard"];
type NewCard = components["schemas"]["ProjectBoardCardCreate"];

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: ["projects", "project-kanban-board"],
  active_workspace_id: "workspace-a",
};
const projectId = "project-a";
const workspaceId = connection.active_workspace_id;
const detail = `/v1/workspaces/${workspaceId}/projects/${projectId}`;
const path = `${detail}/board`;
const project = {
  id: projectId,
  workspace_id: workspaceId,
  name: "Research",
  directory: null,
  board_enabled: true,
};
const initial: Board = {
  project_id: projectId,
  columns: [
    { id: "back", role: "backlog", label: "Backlog" },
    { id: "doing", role: "in_progress", label: "In progress" },
    { id: "done", role: "done", label: "Done" },
  ],
  cards: [
    {
      id: "notes",
      column_id: "back",
      title: "Write notes",
      description: "For Friday",
      taker: null,
      task_type: "task",
    },
    {
      id: "review",
      column_id: "doing",
      title: "Review design",
      description: null,
      taker: { kind: "agent", id: "helper" },
      task_type: "task",
    },
    {
      id: "ship",
      column_id: "done",
      title: "Ship draft",
      description: null,
      taker: null,
      task_type: "task",
    },
  ],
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
};

function setup(
  handler: (request: Request) => Promise<Response>,
  {
    cached = false,
    cardId,
    runs = false,
    ideas = false,
  }: {
    cached?: boolean;
    cardId?: string;
    runs?: boolean;
    ideas?: boolean;
  } = {},
) {
  const fetch = vi.fn(async (request: Request) =>
    new URL(request.url).pathname === detail
      ? Response.json(project)
      : handler(request),
  );
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  if (cached) {
    cache.setQueryData(
      boardKey(connection.baseUrl, workspaceId, projectId),
      initial,
    );
    cache.setQueryData(
      boardCardKey(connection.baseUrl, workspaceId, projectId, "notes"),
      initial.cards[0],
    );
  }
  render(
    <QueryClientProvider client={cache}>
      <BoardTab
        connection={
          runs
            ? {
                ...connection,
                capabilities: [
                  ...connection.capabilities,
                  "project-board-runs",
                  ...(ideas ? ["scenario-runs-ideas"] : []),
                ],
              }
            : connection
        }
        session={
          {
            id: "s1",
            session_participants: [
              { kind: "user", id: "u" },
              {
                kind: "agent",
                id: "m1",
                agent_id: "helper",
              },
            ],
          } as components["schemas"]["Session"]
        }
        sessionHref={(id) => `#/sessions/${id}`}
        workspaceId={workspaceId}
        projectId={projectId}
        projectName={project.name}
        cardHref={(id) => `#/sessions/s1/panel/board/cards/${id}`}
        boardHref="#/sessions/s1/panel/board"
        cardId={cardId}
        onUnauthorized={vi.fn()}
      />
    </QueryClientProvider>,
  );
  return { cache, fetch };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function column(name: string) {
  return within(screen.getByRole("region", { name }));
}

function denied() {
  return Response.json(
    {
      status: 404,
      code: "project_board_unavailable",
      title: "Project board unavailable",
    },
    { status: 404, headers: { "Content-Type": "application/problem+json" } },
  );
}

it("renders API column order, card data and only the offered actions", async () => {
  setup(async () => Response.json(initial));
  await screen.findByRole("heading", { name: "Research board" });
  await screen.findByRole("heading", { name: "Backlog" });
  expect(
    screen
      .getAllByRole("heading", { level: 2 })
      .map((heading) => heading.textContent),
  ).toEqual(["Research board", "Backlog", "In progress", "Done"]);
  expect(column("Backlog").getByText("For Friday")).toBeVisible();
  expect(column("Backlog").getByRole("button", { name: "Take" })).toBeEnabled();
  expect(
    column("Backlog").queryByRole("button", { name: "Finish" }),
  ).toBeNull();
  expect(
    column("In progress").getByText("Taken by agent (helper)"),
  ).toBeVisible();
  expect(
    column("In progress").getByRole("button", { name: "Finish" }),
  ).toBeEnabled();
  expect(
    column("In progress").queryByRole("button", { name: "Take" }),
  ).toBeNull();
  expect(
    column("Done").queryByRole("button", { name: /^(Take|Finish)$/ }),
  ).toBeNull();
});

it("renames a column and refreshes card placement and actions after changes", async () => {
  const board = structuredClone(initial);
  const { cache, fetch } = setup(async (request) => {
    const pathname = new URL(request.url).pathname;
    if (request.method === "GET") return Response.json(board);
    if (pathname === `${path}/columns/doing`) {
      expect(request.method).toBe("PATCH");
      expect(request.headers.get("content-type")).toBe(
        "application/merge-patch+json",
      );
      const body = await request.json();
      expect(body).toEqual({ label: "Building" });
      board.columns[1].label = body.label;
      return Response.json(board.columns[1]);
    }
    const take = pathname === `${path}/cards/notes/take`;
    expect(pathname).toBe(`${path}/cards/notes/${take ? "take" : "finish"}`);
    expect(request.method).toBe("POST");
    const card = board.cards[0];
    if (take) card.taker = { kind: "human", id: "local-human" };
    card.column_id = take ? "doing" : "done";
    return Response.json(card);
  });
  fireEvent.click(
    await screen.findByRole("button", { name: "Rename column “In progress”" }),
  );
  const input = screen.getByRole("textbox", { name: "Column name" });
  fireEvent.change(input, { target: { value: "   " } });
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.change(input, { target: { value: "Building" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByRole("heading", { name: "Building" });
  expect(column("Building").getByText("Review design")).toBeVisible();
  const take = column("Backlog").getByRole("button", { name: "Take" });
  await waitFor(() => expect(take).toBeEnabled());
  fireEvent.click(take);
  expect(await column("Building").findByText("Write notes")).toBeVisible();
  expect(
    column("Building").getByText("Taken by human (local-human)"),
  ).toBeVisible();
  const notes = within(
    column("Building").getByText("Write notes").closest("li") as HTMLElement,
  );
  const finish = notes.getByRole("button", { name: "Finish" });
  await waitFor(() => expect(finish).toBeEnabled());
  fireEvent.click(finish);
  expect(await column("Done").findByText("Write notes")).toBeVisible();
  expect(
    cache.getQueryData(boardKey(connection.baseUrl, workspaceId, projectId)),
  ).toEqual(board);
  expect(
    fetch.mock.calls.filter(
      ([request]) =>
        request.method === "GET" && new URL(request.url).pathname === path,
    ),
  ).toHaveLength(4);
});

it("uses the same creation identifier when retrying unchanged input", async () => {
  const board = structuredClone(initial);
  const writes: NewCard[] = [];
  setup(async (request) => {
    if (request.method === "GET") {
      return writes.length === 1
        ? new Response(null, { status: 503 })
        : Response.json(board);
    }
    expect(new URL(request.url).pathname).toBe(`${path}/cards`);
    const body = (await request.json()) as NewCard;
    writes.push(body);
    if (writes.length === 1) return new Response(null, { status: 503 });
    const created: Card = {
      id: "new",
      column_id: "back",
      title: body.title,
      description: body.description ?? null,
      taker: null,
      task_type: body.task_type || "task",
    };
    board.cards.push(created);
    return Response.json(created, { status: 201 });
  });
  fireEvent.click(await screen.findByRole("button", { name: "New card" }));
  fireEvent.change(screen.getByLabelText("Card title"), {
    target: { value: "Plan launch" },
  });
  fireEvent.change(screen.getByLabelText("Description (optional)"), {
    target: { value: "Confirm dates" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add card" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not save the board change.",
  );
  fireEvent.click(screen.getByRole("button", { name: "Add card" }));
  expect(await column("Backlog").findByText("Plan launch")).toBeVisible();
  expect(writes).toEqual([
    {
      title: "Plan launch",
      description: "Confirm dates",
      creation_id: expect.stringMatching(/^[a-f0-9]+$/),
    },
    writes[0],
  ]);
});

it("clears board cache and removes card content when a mutation loses access", async () => {
  const { cache } = setup(async (request) =>
    request.method === "GET" ? Response.json(initial) : denied(),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Take" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Project board unavailable.",
  );
  expect(screen.queryByText("Write notes")).toBeNull();
  await waitFor(() =>
    expect(
      cache.getQueryData(boardKey(connection.baseUrl, workspaceId, projectId)),
    ).toBeUndefined(),
  );
});

it.each([
  undefined,
  "notes",
])("clears cached content before showing a disabled board or card (%s)", async (cardId) => {
  let denyBoard: (result: Response) => void = () => {};
  const pending = new Promise<Response>((resolve) => {
    denyBoard = resolve;
  });
  const { cache } = setup(
    async (request) =>
      new URL(request.url).pathname === path
        ? pending
        : Response.json(initial.cards[0]),
    { cached: true, cardId },
  );
  expect(screen.queryByText("Write notes")).toBeNull();
  expect(screen.queryByText("For Friday")).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent(
    cardId ? "Loading card" : "Loading board",
  );
  denyBoard(denied());
  expect(await screen.findByRole("alert")).toHaveTextContent(
    cardId ? "Project card unavailable." : "Project board unavailable.",
  );
  expect(screen.queryByText("Write notes")).toBeNull();
  expect(screen.queryByText("For Friday")).toBeNull();
  await waitFor(() => {
    expect(
      cache.getQueryData(boardKey(connection.baseUrl, workspaceId, projectId)),
    ).toBeUndefined();
    expect(
      cache.getQueryData(
        boardCardKey(connection.baseUrl, workspaceId, projectId, "notes"),
      ),
    ).toBeUndefined();
  });
});

it("offers a selectable card link when the clipboard is unavailable", async () => {
  setup(async () => Response.json(initial));
  const href = "#/sessions/s1/panel/board/cards/notes";
  expect(
    await screen.findByRole("link", { name: "Write notes" }),
  ).toHaveAttribute("href", href);
  fireEvent.click(
    screen.getByRole("button", { name: "Copy link to “Write notes”" }),
  );
  expect(await screen.findByRole("textbox", { name: "Card link" })).toHaveValue(
    new URL(href, window.location.href).href,
  );
});

it("edits the task type and initializes Run from current session memberships", async () => {
  const board = structuredClone(initial);
  let runHistoryReads = 0;
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname === `${path}/cards/notes/runs`) {
        runHistoryReads += 1;
        return Response.json({ items: [] });
      }
      if (url.pathname === "/v1/agents") {
        return Response.json({
          items: [{ id: "helper", name: "Blender", archived: false }],
          next_cursor: null,
        });
      }
      if (request.method === "GET" && url.pathname === `${path}/cards/notes`)
        return Response.json(board.cards[0]);
      if (request.method === "GET") return Response.json(board);
      if (request.method === "PATCH") {
        const body = await request.json();
        expect(body).toEqual({ task_type: "bug" });
        board.cards[0].task_type = "bug";
        return Response.json(board.cards[0]);
      }
      throw new Error(`Unexpected ${request.method} ${url.pathname}`);
    },
    { cardId: "notes", runs: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  fireEvent.change(screen.getByRole("combobox", { name: "Type" }), {
    target: { value: "bug" },
  });
  await waitFor(() => expect(board.cards[0].task_type).toBe("bug"));
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  expect(await screen.findByLabelText("Agent")).toHaveValue("helper");
  expect(screen.queryByLabelText("Attach a project result")).toBeNull();
  expect(screen.queryByRole("option", { name: "Ideas" })).toBeNull();
  const name = screen.getByLabelText("Name");
  expect(name).toHaveValue("Blender");
  name.focus();
  for (const value of ["B", "Bl", "Ble", "Blend"]) {
    fireEvent.change(name, { target: { value } });
    expect(name).toHaveFocus();
  }
  expect(screen.getAllByRole("button", { name: "Run" }).at(-1)).toBeEnabled();
  expect(runHistoryReads).toBeGreaterThan(0);
});

it("renders a future card type and disables launching it on a legacy server", async () => {
  const card = { ...initial.cards[0], task_type: "future-type" };
  const { fetch } = setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/runs")) return Response.json({ items: [] });
      if (url.pathname.endsWith("/cards/notes")) return Response.json(card);
      return Response.json(initial);
    },
    { cardId: "notes", runs: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  expect(screen.getByRole("combobox", { name: "Type" })).toHaveValue(
    "future-type",
  );
  expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
  expect(
    fetch.mock.calls.some(([request]) => request.url.includes("/results")),
  ).toBe(false);
});

it("validates Ideas inputs and preserves the launch ID across a retry", async () => {
  const board = structuredClone(initial);
  board.cards[0].task_type = "ideas";
  const launches: components["schemas"]["ProjectBoardCardRunCreate"][] = [];
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/results")) {
        return Response.json({
          items:
            launches.length >= 2
              ? []
              : [
                  {
                    id: "result-1",
                    launch_id: "launch-source",
                    card_id: "other",
                    created_at: "2026-01-01T00:00:00Z",
                  },
                ],
        });
      }
      if (url.pathname === "/v1/agents") {
        return Response.json({ items: [{ id: "helper", name: "Blender" }] });
      }
      if (url.pathname.endsWith("/runs")) {
        if (request.method === "POST") {
          launches.push(await request.json());
          return Response.json({ title: "Temporary error" }, { status: 503 });
        }
        return Response.json({ items: [] });
      }
      if (url.pathname.endsWith("/cards/notes"))
        return Response.json(board.cards[0]);
      return Response.json(board);
    },
    { cardId: "notes", runs: true, ideas: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  const form = within(screen.getByRole("region", { name: "Run" }));
  const run = await form.findByRole("button", { name: "Run" });
  const add = await form.findByRole("button", { name: "Add agent" });
  expect(run).toBeDisabled();
  fireEvent.click(add);
  fireEvent.change(form.getAllByLabelText("Name")[1], {
    target: { value: "Second" },
  });
  const limit = form.getByLabelText("Proposals per participant (1–10)");
  fireEvent.change(limit, { target: { value: "11" } });
  expect(run).toBeDisabled();
  fireEvent.change(limit, { target: { value: "2" } });
  await form.findByRole("option", { name: /launch-source/ });
  fireEvent.change(form.getByLabelText("Attach a project result"), {
    target: { value: "result-1" },
  });
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(1));
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(2));
  expect(launches[0]).toEqual(launches[1]);
  await form.findByRole("option", { name: "Result unavailable" });
  expect(run).toBeDisabled();
  expect(launches[0]).toMatchObject({
    task_type: "ideas",
    max_proposals: 2,
    input_result_id: "result-1",
  });
});
