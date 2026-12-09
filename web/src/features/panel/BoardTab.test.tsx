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
    },
    {
      id: "review",
      column_id: "doing",
      title: "Review design",
      description: null,
      taker: { kind: "agent", id: "helper" },
    },
    {
      id: "ship",
      column_id: "done",
      title: "Ship draft",
      description: null,
      taker: null,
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
  { cached = false, cardId }: { cached?: boolean; cardId?: string } = {},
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
        connection={connection}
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
