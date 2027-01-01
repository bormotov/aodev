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
    review = false,
    debate = false,
    memberRoles,
    links = false,
    artifacts = false,
    session: sessionOverrides,
  }: {
    cached?: boolean;
    cardId?: string;
    runs?: boolean;
    ideas?: boolean;
    review?: boolean;
    debate?: boolean;
    memberRoles?: string[];
    links?: boolean;
    artifacts?: boolean;
    session?: Partial<components["schemas"]["Session"]>;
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
          runs || links || artifacts
            ? {
                ...connection,
                capabilities: [
                  ...connection.capabilities,
                  ...(runs ? ["project-board-runs"] : []),
                  ...(memberRoles ? ["session-roles"] : []),
                  ...(ideas || review || debate ? ["scenario-runs-ideas"] : []),
                  ...(review ? ["scenario-runs-review"] : []),
                  ...(debate ? ["scenario-runs-debate"] : []),
                  ...(links ? ["task-session-links"] : []),
                  ...(artifacts
                    ? ["task-artifact-references", "task-result-history"]
                    : []),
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
                session_role_ids: memberRoles,
              },
            ],
            ...sessionOverrides,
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
  for (const [scope, label] of [
    [screen, "New card"],
    [column("Backlog"), "Rename column “Backlog”"],
    [column("Backlog"), "Take"],
    [column("In progress"), "Finish"],
  ] as const) {
    const action = scope.getByRole("button", { name: label });
    expect(action).toBeEnabled();
    expect(action).toHaveAttribute("title", label);
    expect(action.textContent).toBe("");
    expect(action.querySelector("svg path")).toBeInTheDocument();
  }
  expect(
    column("Backlog").queryByRole("button", { name: "Finish" }),
  ).toBeNull();
  expect(
    column("In progress").getByRole("img", { name: "Taken by agent" }),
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
    column("Building").getByRole("img", { name: "Taken by human" }),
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

it("links the selected panel card to the full board and resets the launch roster after Cancel", async () => {
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/runs")) return Response.json({ items: [] });
      if (url.pathname.endsWith("/cards/notes"))
        return Response.json(initial.cards[0]);
      if (url.pathname === "/v1/agents")
        return Response.json({
          items: [{ id: "helper", name: "Helper", archived: false }],
          next_cursor: null,
        });
      if (url.pathname === "/v1/roles")
        return Response.json({
          items: [{ id: "reader", name: "Reader", archived: false }],
          next_cursor: null,
        });
      return Response.json(initial);
    },
    { cardId: "notes", runs: true, memberRoles: ["reader"] },
  );
  expect(
    await screen.findByRole("link", { name: "Open full board" }),
  ).toHaveAttribute("href", "#/projects/project-a/board/cards/notes");
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  let dialog = within(
    await screen.findByRole("dialog", { name: "Run “Write notes”" }),
  );
  expect(await dialog.findByRole("combobox", { name: "Agent" })).toHaveValue(
    "helper",
  );
  fireEvent.click(dialog.getByText("Roles", { exact: true }));
  expect(await dialog.findByRole("checkbox", { name: "Reader" })).toBeChecked();
  fireEvent.click(dialog.getByRole("checkbox", { name: "Reader" }));
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  fireEvent.click(await screen.findByRole("button", { name: "Run" }));
  dialog = within(
    await screen.findByRole("dialog", { name: "Run “Write notes”" }),
  );
  fireEvent.click(await dialog.findByText("Roles", { exact: true }));
  expect(await dialog.findByRole("checkbox", { name: "Reader" })).toBeChecked();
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

it("offers Review controls only when the capability is advertised", async () => {
  const board = structuredClone(initial);
  const handler = async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/runs")) return Response.json({ items: [] });
    if (url.pathname.endsWith("/cards/notes"))
      return Response.json(board.cards[0]);
    if (request.method === "GET") return Response.json(board);
    throw new Error(`Unexpected ${request.method} ${url.pathname}`);
  };
  setup(handler, { cardId: "notes", runs: true, ideas: true });
  await screen.findByRole("heading", { name: "Write notes" });
  expect(screen.queryByRole("option", { name: "Review" })).toBeNull();
  cleanup();
  setup(handler, { cardId: "notes", runs: true, ideas: true, review: true });
  await screen.findByRole("heading", { name: "Write notes" });
  fireEvent.change(screen.getByRole("combobox", { name: "Type" }), {
    target: { value: "review" },
  });
  expect(screen.getByRole("option", { name: "Review" })).toBeInTheDocument();
  cleanup();
  setup(handler, { runs: true, ideas: true, review: true });
  await screen.findByRole("heading", { name: "Research board" });
  fireEvent.click(screen.getByRole("button", { name: "New card" }));
  expect(screen.getByRole("option", { name: "Review" })).toBeInTheDocument();
});

it("validates Review inputs, holder removal, repeated agents, limits and retries", async () => {
  const board = structuredClone(initial);
  board.cards[0].task_type = "review";
  const launches: components["schemas"]["ProjectBoardCardRunCreate"][] = [];
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/results")) {
        return Response.json({
          items: [
            {
              id: "result-1",
              launch_id: "launch-source",
              card_id: "other",
              created_at: "2026-01-01T00:00:00Z",
              kind: "review",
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
    { cardId: "notes", runs: true, review: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  const form = within(screen.getByRole("region", { name: "Run" }));
  const run = await form.findByRole("button", { name: "Run" });
  expect(run).toBeDisabled();
  const add = await form.findByRole("button", { name: "Add agent" });
  expect(form.getByRole("button", { name: "Remove agent" })).toBeDisabled();
  expect(add.closest(".inline-actions")).toBeTruthy();
  const final = run.closest(".final-actions") as HTMLElement;
  expect(
    within(final)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Run", "Cancel"]);
  fireEvent.click(add);
  fireEvent.click(add);
  fireEvent.click(add);
  expect(add).toBeDisabled();
  fireEvent.click(form.getAllByRole("button", { name: "Remove agent" })[3]);
  expect(add).toBeEnabled();
  const names = form.getAllByLabelText("Name");
  fireEvent.change(names[1], { target: { value: "Second" } });
  fireEvent.change(names[2], { target: { value: "Third" } });
  const holder = form.getByLabelText("Draft holder");
  const second = within(holder).getByRole("option", { name: "Second" });
  fireEvent.change(holder, {
    target: { value: (second as HTMLOptionElement).value },
  });
  await waitFor(() => expect(run).toBeEnabled());

  fireEvent.click(form.getAllByRole("button", { name: "Remove agent" })[1]);
  expect(run).toBeDisabled();
  fireEvent.change(holder, {
    target: {
      value: (
        within(holder).getByRole("option", {
          name: "Third",
        }) as HTMLOptionElement
      ).value,
    },
  });
  await waitFor(() => expect(run).toBeEnabled());
  expect(form.getAllByLabelText("Agent")[0]).toHaveValue("helper");
  expect(form.getAllByLabelText("Agent")[1]).toHaveValue("helper");

  const rounds = form.getByLabelText("Round limit (1–10)");
  fireEvent.change(rounds, { target: { value: "0" } });
  expect(run).toBeDisabled();
  fireEvent.change(rounds, { target: { value: "11" } });
  expect(run).toBeDisabled();
  fireEvent.change(rounds, { target: { value: "1" } });
  await waitFor(() => expect(run).toBeEnabled());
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
  expect(launches[0]).toMatchObject({
    task_type: "review",
    holder_index: 1,
    max_rounds: 1,
    input_result_id: "result-1",
    agent_participants: [
      { agent_id: "helper", display_name: "Blender" },
      { agent_id: "helper", display_name: "Third" },
    ],
  });
  expect(launches[0]).not.toHaveProperty("max_proposals");

  fireEvent.change(rounds, { target: { value: "2" } });
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(3));
  expect(launches[2].launch_id).not.toBe(launches[0].launch_id);
  expect(launches[2]).toMatchObject({ max_rounds: 2, holder_index: 1 });
});

it("renders Review results from card history", async () => {
  const board = structuredClone(initial);
  board.cards[0].task_type = "review";
  const reviewResult: components["schemas"]["ProjectBoardResult"] = {
    id: "review-result",
    card_id: "notes",
    launch_id: "review-launch",
    created_at: "2026-01-01T00:00:00Z",
    kind: "review",
    failures: ["Reviewer missed a reply."],
    options: [],
    unscored_option_ids: [],
    review: {
      holder: { membership_id: "m2", agent_id: "helper", name: "Holder" },
      rounds: 2,
      draft: "Final reviewed draft.",
      open_disagreement_ids: ["thread-two"],
      accepted_risk_ids: ["thread-one"],
      threads: [
        {
          id: "thread-one",
          author: { membership_id: "m1", agent_id: "helper", name: "Reviewer" },
          round: 1,
          classification: "blocking",
          text: "First blocker",
          replies: [{ round: 1, text: "Addressed first" }],
          decision: {
            outcome: "accepted_risk",
            actor_id: "local-human",
            actor_name: "User",
            round: 1,
          },
        },
        {
          id: "thread-two",
          author: { membership_id: "m1", agent_id: "helper", name: "Reviewer" },
          round: 2,
          classification: "blocking",
          text: "Second blocker",
          replies: [{ round: 2, text: "Partly addressed" }],
        },
        {
          id: "thread-three",
          author: { membership_id: "m1", agent_id: "helper", name: "Reviewer" },
          round: 2,
          classification: "suggestion",
          text: "Polish",
          replies: [{ round: 2, text: "Polished" }],
          decision: {
            outcome: "resolved",
            actor_id: "m1",
            actor_name: "Reviewer",
            round: 2,
          },
        },
      ],
    },
  };
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/runs")) {
        return Response.json({
          items: [
            {
              launch_id: "review-launch",
              session_id: "s1",
              task_type: "review",
              created_at: "2026-01-01T00:00:00Z",
              available: true,
              scenario_status: "completed",
              result_id: "review-result",
            },
          ],
        });
      }
      if (url.pathname.endsWith("/results/review-result"))
        return Response.json(reviewResult);
      if (url.pathname.endsWith("/cards/notes"))
        return Response.json(board.cards[0]);
      return Response.json(board);
    },
    { cardId: "notes", runs: true, review: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  fireEvent.click(await screen.findByText("Review result"));
  const disagreements = await screen.findByRole("region", {
    name: "Open disagreements",
  });
  expect(within(disagreements).getByText("Second blocker")).toBeVisible();
  expect(within(disagreements).queryByText("First blocker")).toBeNull();
  const risks = screen.getByRole("region", { name: "Accepted risks" });
  expect(within(risks).getByText("First blocker")).toBeVisible();
  expect(
    within(risks).getByText("Accepted risk by User · round 1"),
  ).toBeVisible();
  expect(screen.getByText("Final reviewed draft.")).toBeVisible();
  expect(screen.getByText("Reviewer missed a reply.")).toBeVisible();
});

it("offers Debate only when the capability is advertised and gates legacy cards", async () => {
  const board = structuredClone(initial);
  const handler = async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/runs")) return Response.json({ items: [] });
    if (url.pathname.endsWith("/cards/notes"))
      return Response.json(board.cards[0]);
    if (request.method === "GET") return Response.json(board);
    throw new Error(`Unexpected ${request.method} ${url.pathname}`);
  };
  setup(handler, { cardId: "notes", runs: true, ideas: true });
  await screen.findByRole("heading", { name: "Write notes" });
  expect(screen.queryByRole("option", { name: "Debate" })).toBeNull();
  cleanup();

  setup(handler, { runs: true, ideas: true });
  await screen.findByRole("heading", { name: "Research board" });
  fireEvent.click(screen.getByRole("button", { name: "New card" }));
  expect(screen.queryByRole("option", { name: "Debate" })).toBeNull();
  cleanup();

  board.cards[0].task_type = "debate";
  setup(handler, { cardId: "notes", runs: true, ideas: true });
  await screen.findByRole("heading", { name: "Write notes" });
  expect(screen.getByRole("combobox", { name: "Type" })).toHaveValue("debate");
  expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
  cleanup();

  setup(handler, { cardId: "notes", runs: true, ideas: true, debate: true });
  await screen.findByRole("heading", { name: "Write notes" });
  expect(screen.getByRole("combobox", { name: "Type" })).toHaveValue("debate");
  expect(screen.getByRole("button", { name: "Run" })).toBeEnabled();
  cleanup();

  setup(handler, { runs: true, ideas: true, debate: true });
  await screen.findByRole("heading", { name: "Research board" });
  fireEvent.click(screen.getByRole("button", { name: "New card" }));
  expect(screen.getByRole("option", { name: "Debate" })).toBeInTheDocument();
});

it("validates Debate roster and round limits and retries with the same launch ID", async () => {
  const board = structuredClone(initial);
  board.cards[0].task_type = "debate";
  const launches: components["schemas"]["ProjectBoardCardRunCreate"][] = [];
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/results")) {
        return Response.json({
          items: [
            {
              id: "result-1",
              launch_id: "launch-source",
              card_id: "other",
              created_at: "2026-01-01T00:00:00Z",
              kind: "debate",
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
    { cardId: "notes", runs: true, ideas: true, debate: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  const form = within(screen.getByRole("region", { name: "Run" }));
  const run = await form.findByRole("button", { name: "Run" });
  const add = await form.findByRole("button", { name: "Add agent" });
  expect(run).toBeDisabled();
  expect(form.queryByLabelText("Draft holder")).toBeNull();
  expect(form.queryByLabelText("Proposals per participant (1–10)")).toBeNull();
  const rounds = form.getByLabelText("Round limit (1–10)");
  const names = form.getAllByLabelText("Name");
  fireEvent.change(names[0], { target: { value: "First" } });
  fireEvent.click(add);
  fireEvent.change(form.getAllByLabelText("Name")[1], {
    target: { value: "Second" },
  });
  fireEvent.change(rounds, { target: { value: "0" } });
  expect(run).toBeDisabled();
  fireEvent.change(rounds, { target: { value: "11" } });
  expect(run).toBeDisabled();
  fireEvent.change(rounds, { target: { value: "1" } });
  await waitFor(() => expect(run).toBeEnabled());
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
  expect(launches[0]).toMatchObject({
    task_type: "debate",
    max_rounds: 1,
    input_result_id: "result-1",
    agent_participants: [
      { agent_id: "helper", display_name: "First" },
      { agent_id: "helper", display_name: "Second" },
    ],
  });
  expect(launches[0]).not.toHaveProperty("holder_index");
  expect(launches[0]).not.toHaveProperty("max_proposals");

  fireEvent.change(rounds, { target: { value: "2" } });
  await waitFor(() => expect(run).toBeEnabled());
  fireEvent.click(run);
  await waitFor(() => expect(launches).toHaveLength(3));
  expect(launches[2].launch_id).not.toBe(launches[0].launch_id);
  expect(launches[2]).toMatchObject({ max_rounds: 2 });
});

const linkedSession = (
  id: string,
  overrides: Partial<components["schemas"]["LinkedSessionSummary"]> = {},
): components["schemas"]["LinkedSessionSummary"] => ({
  session_id: id,
  available: true,
  latest_at: "2026-12-27T12:00:00Z",
  origins: ["creation", "take"],
  title: `Linked ${id}`,
  active_turn_id: null,
  waiting_for_user: false,
  ...overrides,
});

it("shows linked-session previews and a paginated complete view with origins in the compact board", async () => {
  const board = structuredClone(initial);
  const previews = [
    linkedSession("waiting", {
      title: "Waiting linked",
      active_turn_id: "turn",
      waiting_for_user: true,
      origins: ["creation", "take"],
    }),
    linkedSession("running", {
      title: "Running linked",
      active_turn_id: "turn",
      origins: ["run"],
    }),
    linkedSession("gone", {
      available: false,
      title: undefined,
      active_turn_id: undefined,
      waiting_for_user: undefined,
      origins: ["take_into_chat"],
    }),
  ];
  const all = [
    ...previews.map((item, index) => ({
      ...item,
      events: [
        {
          event_id: `event-${index}`,
          origin: item.origins[0],
          created_at: item.latest_at,
          message_id: item.available ? `message-${index}` : null,
        },
      ],
    })),
    {
      ...linkedSession("fourth", {
        title: "Fourth linked",
        origins: ["run"],
      }),
      events: [
        {
          event_id: "event-fourth",
          origin: "run",
          created_at: "2026-12-27T12:00:00Z",
          message_id: "message-fourth",
        },
      ],
    },
    {
      ...linkedSession("fifth", {
        title: "Fifth linked",
        origins: ["creation"],
      }),
      events: [
        {
          event_id: "event-fifth",
          origin: "creation",
          created_at: "2026-12-27T12:00:00Z",
          message_id: "message-fifth",
        },
      ],
    },
  ];
  Object.assign(board.cards[0], {
    linked_session_count: 5,
    linked_sessions: previews,
    session_count: 2,
    recent_sessions: [],
  });
  const { fetch } = setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname === `${path}/cards/notes/sessions`) {
        const cursor = url.searchParams.get("cursor");
        return Response.json(
          cursor
            ? { items: [all[1], all[3], all[4]], next_cursor: null }
            : { items: all.slice(0, 3), next_cursor: "page-2" },
        );
      }
      if (url.pathname === `${path}/cards/notes/runs`)
        return Response.json({ items: [] });
      return Response.json(board);
    },
    { links: true },
  );
  const heading = await screen.findByRole("heading", { name: "Write notes" });
  const item = heading.closest("li") as HTMLElement;
  expect(item.querySelectorAll(".board-session-preview")).toHaveLength(3);
  expect(
    within(item).getByRole("link", {
      name: /Waiting linked.*Created here.*Taken by agent.*waiting for answer/i,
    }),
  ).toHaveAttribute("href", "#/sessions/waiting");
  expect(
    within(item).getByRole("button", {
      name: "Show sessions (+2)",
    }),
  ).toBeVisible();
  expect(
    within(item).getByRole("button", { name: /Chat unavailable/ }),
  ).toBeDisabled();
  fireEvent.click(
    within(item).getByRole("button", {
      name: "Show sessions (+2)",
    }),
  );
  const section = within(item).getByRole("region", {
    name: "Sessions",
  });
  expect(await within(section).findByText("Waiting linked")).toBeVisible();
  expect(within(section).getByText("Created here")).toBeVisible();
  expect(within(section).getByText("Taken by agent")).toBeVisible();
  expect(
    within(section).getByRole("img", {
      name: /Chat unavailable.*Taken into chat/,
    }),
  ).toBeVisible();
  await within(section).findByRole("button", { name: "Load more" });
  fireEvent.click(within(section).getByRole("button", { name: "Load more" }));
  expect(await within(section).findByText("Fifth linked")).toBeVisible();
  expect(
    within(section)
      .getAllByRole("listitem")
      .map((row) => row.textContent),
  ).toHaveLength(5);
  const paths = (fetch.mock.calls as unknown as [Request][]).map(
    ([request]) => new URL(request.url).pathname,
  );
  expect(
    paths.filter((value) => value.endsWith("/cards/notes/sessions")),
  ).toHaveLength(2);
  expect(paths.some((value) => value.endsWith("/runs"))).toBe(false);
});

it("shows linked sessions alongside unchanged previous runs in compact details", async () => {
  const board = structuredClone(initial);
  const linked = linkedSession("linked", {
    title: "Taken chat",
    origins: ["take"],
  });
  Object.assign(board.cards[0], {
    linked_session_count: 1,
    linked_sessions: [linked],
  });
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname === `${path}/cards/notes/sessions`)
        return Response.json({
          items: [
            {
              ...linked,
              events: [
                {
                  event_id: "event-linked",
                  origin: "take",
                  created_at: linked.latest_at,
                  message_id: "message-linked",
                },
              ],
            },
          ],
          next_cursor: null,
        });
      if (url.pathname === `${path}/cards/notes/runs`)
        return Response.json({
          items: [
            {
              launch_id: "launch-1",
              session_id: "s1",
              task_type: "task",
              created_at: "2026-12-27T12:00:00Z",
              available: true,
              title: "Previous launch",
            },
          ],
        });
      if (url.pathname === `${path}/cards/notes`)
        return Response.json(board.cards[0]);
      return Response.json(board);
    },
    { cardId: "notes", runs: true, links: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  const history = await screen.findByRole("region", { name: "Previous runs" });
  expect(
    await within(history).findByRole("link", { name: /Previous launch/ }),
  ).toBeVisible();
  const section = screen.getByRole("region", { name: "Sessions" });
  fireEvent.click(within(section).getByRole("button", { name: "Sessions" }));
  expect(
    await within(section).findByRole("link", {
      name: /Taken chat.*Taken by agent/,
    }),
  ).toHaveAttribute("href", "#/sessions/linked");
  expect(within(history).getByText(/Previous launch/)).toBeVisible();
});

it("keeps launch-only detail without linked previews or Take into chat when links are unsupported", async () => {
  const board = structuredClone(initial);
  Object.assign(board.cards[0], {
    linked_session_count: 3,
    linked_sessions: [linkedSession("hidden")],
  });
  const { fetch } = setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname === `${path}/cards/notes/runs`)
        return Response.json({
          items: [
            {
              launch_id: "launch-1",
              session_id: "s1",
              task_type: "task",
              created_at: "2026-12-27T12:00:00Z",
              available: true,
              title: "Previous launch",
            },
          ],
        });
      if (url.pathname === `${path}/cards/notes`)
        return Response.json(board.cards[0]);
      return Response.json(board);
    },
    { cardId: "notes", runs: true },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  expect(
    await screen.findByRole("link", { name: /Previous launch/ }),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Take into chat" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Sessions" })).toBeNull();
  expect(document.querySelector(".board-session-preview")).toBeNull();
  const paths = (fetch.mock.calls as unknown as [Request][]).map(
    ([request]) => new URL(request.url).pathname,
  );
  expect(
    paths.some(
      (value) =>
        value.endsWith("/sessions") ||
        value.includes("/board-cards/") ||
        value.endsWith("/tasks") ||
        value.endsWith("/take-into-chat"),
    ),
  ).toBe(false);
});

it("offers Take into chat first, sends literal card text directly, and reuses retry identity until admitted", async () => {
  const board = structuredClone(initial);
  const attempts: components["schemas"]["TakeIntoChatInput"][] = [];
  let failFirst: (error: Error) => void = () => {};
  const first = new Promise<Response>((_resolve, reject) => {
    failFirst = reject;
  });
  let pendingFirst = true;
  const { fetch } = setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname === `${path}/cards/notes/take-into-chat`) {
        expect(request.method).toBe("POST");
        const body =
          (await request.json()) as components["schemas"]["TakeIntoChatInput"];
        attempts.push(body);
        if (pendingFirst) {
          pendingFirst = false;
          return first;
        }
        return Response.json(
          { id: "turn-1", status: "running", user_message_id: "message-1" },
          { status: 202 },
        );
      }
      return Response.json(board);
    },
    {
      links: true,
      session: { project_id: projectId },
    },
  );
  const heading = await screen.findByRole("heading", { name: "Write notes" });
  const item = heading.closest("li") as HTMLElement;
  const actions = Array.from(
    item.querySelectorAll<HTMLButtonElement>(".board-card-actions button"),
  );
  expect(actions.map((button) => button.getAttribute("aria-label"))).toEqual([
    "Take into chat",
    "Take",
    "Copy link to “Write notes”",
  ]);
  const take = actions[0];
  expect(take).toHaveAttribute("title", "Take into chat");
  expect(take.querySelector("svg path")).toHaveAttribute(
    "transform",
    "rotate(-90 480 -480)",
  );
  fireEvent.click(take);
  await waitFor(() => expect(attempts).toHaveLength(1));
  expect(attempts[0]).toEqual({
    session_id: "s1",
    request_id: expect.stringMatching(/^[0-9a-f]{32}$/),
  });
  expect(take).toBeDisabled();
  expect(take).toHaveAttribute("aria-busy", "true");
  expect(screen.queryByRole("dialog")).toBeNull();
  await act(async () => {
    failFirst(new TypeError("offline"));
  });
  expect(
    await screen.findByText("Could not take this card into chat."),
  ).toBeVisible();
  expect(take).toBeEnabled();
  fireEvent.click(take);
  await waitFor(() => expect(attempts).toHaveLength(2));
  expect(attempts[1].request_id).toBe(attempts[0].request_id);
  await waitFor(() =>
    expect(
      screen.queryByText("Could not take this card into chat."),
    ).toBeNull(),
  );
  await waitFor(() => expect(take).toBeEnabled());
  fireEvent.click(take);
  await waitFor(() => expect(attempts).toHaveLength(3));
  expect(attempts[2].request_id).not.toBe(attempts[0].request_id);
  const posts = (fetch.mock.calls as unknown as [Request][])
    .map(([request]) => new URL(request.url).pathname)
    .filter((value) => value.endsWith("/take-into-chat"));
  expect(posts).toHaveLength(3);
});

it("takes a card into chat from compact details without opening the Run dialog", async () => {
  const board = structuredClone(initial);
  const attempts: components["schemas"]["TakeIntoChatInput"][] = [];
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname === `${path}/cards/notes/take-into-chat`) {
        attempts.push(
          (await request.json()) as components["schemas"]["TakeIntoChatInput"],
        );
        return Response.json(
          { id: "turn-1", status: "running", user_message_id: "message-1" },
          { status: 202 },
        );
      }
      if (url.pathname === `${path}/cards/notes`)
        return Response.json(board.cards[0]);
      return Response.json(board);
    },
    {
      cardId: "notes",
      links: true,
      session: { project_id: projectId },
    },
  );
  await screen.findByRole("heading", { name: "Write notes" });
  const action = screen.getByRole("button", { name: "Take into chat" });
  expect(action.closest(".board-card-actions")?.querySelector("button")).toBe(
    action,
  );
  fireEvent.click(action);
  await waitFor(() => expect(attempts).toHaveLength(1));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it.each([
  ["server lacks task-session-links", false, { project_id: projectId }],
  ["session is in another project", true, { project_id: "other-project" }],
  ["session is projectless", true, { project_id: null }],
  [
    "session is delegated",
    true,
    {
      project_id: projectId,
      assignment: {
        id: "assignment-1",
        parent_session_id: "parent",
        child_session_id: "s1",
        executor_id: "helper",
        status: "active",
        depth: 1,
      },
    },
  ],
  [
    "session turn is active",
    true,
    { project_id: projectId, active_turn_id: "turn" },
  ],
  [
    "session waits for input",
    true,
    { project_id: projectId, waiting_for_user: true },
  ],
  [
    "session scenario is running",
    true,
    {
      project_id: projectId,
      scenario: {
        message_id: "message-1",
        phase: "proposal",
        completed_steps: 0,
        total_steps: 2,
        failure_count: 0,
        status: "running",
      },
    },
  ],
] as const)("hides Take into chat when the %s", async (_name, links, session) => {
  const board = structuredClone(initial);
  setup(async () => Response.json(board), {
    links,
    session: session as Partial<components["schemas"]["Session"]>,
  });
  await screen.findByRole("heading", { name: "Write notes" });
  expect(screen.queryByRole("button", { name: "Take into chat" })).toBeNull();
  expect(
    screen.getAllByRole("button", { name: "Take" }).length,
  ).toBeGreaterThan(0);
});

it("shows grouped input artifacts and per-result outputs in the compact board", async () => {
  const board = structuredClone(initial);
  board.cards[0].input_artifacts = [
    {
      id: "input-1",
      kind: "openspec",
      reference: {
        change: "add-greeting",
        archived: false,
        artifact: "tasks",
        section: "2",
      },
      created_at: "2026-12-10T12:00:00Z",
      section_heading: "2. Verify greeting",
      status: "available",
    },
  ];
  board.cards[0].active_workers = [];
  board.cards[0].result_count = 1;
  setup(
    async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/cards/notes/results")) {
        return Response.json({
          items: [
            {
              id: "result-1",
              created_at: "2026-12-10T12:05:00Z",
              outcome: "completed",
              output_artifacts: [
                {
                  id: "output-1",
                  kind: "openspec",
                  reference: {
                    change: "add-greeting",
                    archived: false,
                    artifact: "design",
                  },
                  created_at: "2026-12-10T12:05:00Z",
                  status: "ambiguous",
                },
              ],
            },
          ],
          next_cursor: null,
        });
      }
      return Response.json(board);
    },
    { artifacts: true },
  );

  await screen.findByRole("heading", { name: "Research board" });
  fireEvent.click(screen.getByRole("button", { name: "Artifacts (1)" }));
  expect(
    screen.getByRole("link", { name: /Tasks · 2\. Verify greeting/ }),
  ).toHaveAttribute(
    "href",
    "#/sessions/s1/panel/openspec/changes/add-greeting/tasks/2",
  );

  fireEvent.click(screen.getByTitle("Results (1)"));
  expect(await screen.findByText("Artifact outputs")).toBeVisible();
  expect(screen.getByText("Design")).toBeVisible();
  expect(screen.getByText("Ambiguous")).toBeVisible();
  expect(screen.queryByRole("link", { name: /Design/ })).toBeNull();
});
