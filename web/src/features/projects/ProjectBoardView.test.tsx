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
import type { BoardSnapshot } from "./boardPresentation";
import { ProjectBoardView } from "./ProjectBoardView";
import { BOARD_REFRESH_MS, boardKey } from "./useProjectBoard";

const project = { id: "p", workspace_id: "w", name: "Atlas", directory: null };
const baseUrl = "https://example.test/v1";
const boardPath = "/v1/workspaces/w/projects/p/board";
const launchPath = `${boardPath}/cards/card/runs`;
const launchDate = "2026-12-27T12:00:00Z";
const summaries: components["schemas"]["ProjectBoardSessionSummary"][] = [
  {
    session_id: "waiting",
    created_at: launchDate,
    available: true,
    title: "Old waiting chat",
    active_turn_id: "turn",
    waiting_for_user: true,
  },
  {
    session_id: "running",
    created_at: launchDate,
    available: true,
    title: "Active chat",
    active_turn_id: "turn",
  },
  { session_id: "deleted", created_at: launchDate, available: false },
];
const board: BoardSnapshot = {
  project_id: project.id,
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
  handler: (request: Request, path: string) => Response | Promise<Response>,
  options: { cardId?: string; capabilities?: string[] } = {},
) {
  const fetch = vi.fn((request: Request) =>
    Promise.resolve(handler(request, new URL(request.url).pathname)),
  );
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={cache}>
      <ProjectBoardView
        api={createApi(baseUrl, "", () => {})}
        connection={{
          baseUrl,
          token: "",
          version: "1.0",
          implementation: "test",
          active_workspace_id: "w",
          capabilities: [
            "project-kanban-board",
            ...(options.capabilities ?? []),
          ],
        }}
        project={project}
        cardId={options.cardId}
      />
    </QueryClientProvider>,
  );
  const getCount = (path: string) =>
    fetch.mock.calls.filter(
      ([request]) =>
        request.method === "GET" && new URL(request.url).pathname === path,
    ).length;
  return { fetch, cache, view, getCount };
}

afterEach(() => {
  cleanup();
  focusManager.setFocused(undefined);
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "#/");
});

const column = (name: string) => within(screen.getByRole("region", { name }));
const card = () => within(screen.getByRole("article", { name: "Write notes" }));
const runsCapability = ["project-board-runs"];

it("keeps all columns visible and moves or edits cards only after a successful write", async () => {
  const state = structuredClone(board);
  let failTake = true;
  const user = userEvent.setup();
  setup(
    async (request, path) => {
      if (request.method === "GET") return Response.json(state);
      if (path.endsWith("/take")) {
        if (failTake)
          return Response.json(
            { title: "Write failed", code: "server_error" },
            { status: 500 },
          );
        state.cards[0].column_id = "doing";
      } else if (path.endsWith("/finish")) {
        state.cards[0].column_id = "done";
      } else if (path.endsWith("/columns/done")) {
        state.columns[2].label = (await request.json()).label;
        return Response.json(state.columns[2]);
      } else if (path.endsWith("/cards/card")) {
        state.cards[0].task_type = (await request.json()).task_type;
      } else if (path.endsWith("/cards")) {
        const created = {
          ...(await request.json()),
          id: "created",
          column_id: "back",
          taker: null,
        };
        state.cards.push(created);
        return Response.json(created, { status: 201 });
      }
      return Response.json(state.cards[0]);
    },
    { capabilities: runsCapability },
  );
  await screen.findByRole("heading", { name: "Backlog" });
  expect(column("Backlog").getByText("1 card")).toBeVisible();
  expect(column("In progress").getByText("No cards.")).toBeVisible();
  expect(column("Done").getByText("0 cards")).toBeVisible();
  expect(card().queryByRole("button", { name: "Finish" })).toBeNull();
  fireEvent.click(card().getByRole("button", { name: "Take" }));
  expect(await screen.findByText("Write failed")).toBeVisible();
  expect(
    column("Backlog").getByRole("heading", { name: "Write notes" }),
  ).toBeVisible();
  failTake = false;
  fireEvent.click(card().getByRole("button", { name: "Take" }));
  expect(
    await column("In progress").findByRole("heading", { name: "Write notes" }),
  ).toBeVisible();
  fireEvent.click(card().getByRole("button", { name: "Finish" }));
  expect(
    await column("Done").findByRole("heading", { name: "Write notes" }),
  ).toBeVisible();
  expect(card().queryByRole("button", { name: "Take" })).toBeNull();
  await user.click(
    card().getByRole("button", { name: "More actions Write notes" }),
  );
  const changeType = await screen.findByRole("menuitem", {
    name: "Change type",
  });
  changeType.focus();
  await user.keyboard("{ArrowRight}");
  await user.click(await screen.findByRole("menuitemradio", { name: "Bug" }));
  expect(await card().findByText("Bug", { exact: true })).toBeInTheDocument();

  fireEvent.click(
    column("Done").getByRole("button", { name: "Rename column “Done”" }),
  );
  fireEvent.change(column("Done").getByLabelText("Column name"), {
    target: { value: "Shipped" },
  });
  fireEvent.click(column("Done").getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("heading", { name: "Shipped" })).toBeVisible();

  const addCard = column("Backlog").getByRole("button", {
    name: "Add card",
  });
  expect(addCard).toHaveClass("icon-btn");
  expect(addCard).toHaveAttribute("title", "Add card to Backlog");
  expect(addCard.querySelector(".material-symbol")).toBeTruthy();
  fireEvent.click(addCard);
  fireEvent.change(column("Backlog").getByLabelText("Card title"), {
    target: { value: "New work" },
  });
  fireEvent.click(column("Backlog").getByRole("button", { name: "Add card" }));
  expect(
    await column("Backlog").findByRole("heading", { name: "New work" }),
  ).toBeVisible();
  expect(column("Backlog").getByText("1 card")).toBeVisible();
});

it("focuses the card in its current column and copies and expands it in place", async () => {
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(90);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(30);
  const state = structuredClone(board);
  state.cards[0].column_id = "done";
  const { getCount } = setup(() => Response.json(state), { cardId: "card" });
  const selected = await columnEventually("Done", "Write notes");
  await waitFor(() => expect(selected).toHaveFocus());
  const expand = card().getByRole("button", { name: "Show full description" });
  fireEvent.click(expand);
  expect(card().getByRole("button", { name: "Show less" })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  const user = userEvent.setup();
  const copied = vi.spyOn(navigator.clipboard, "writeText");
  await user.click(
    card().getByRole("button", { name: "More actions Write notes" }),
  );
  await user.click(screen.getByRole("menuitem", { name: "Copy link" }));
  expect(copied).toHaveBeenCalledWith(
    new URL("#/projects/p/board/cards/card", window.location.href).href,
  );
  expect(getCount(`${boardPath}/cards/card`)).toBe(0);
});

async function columnEventually(heading: string, label: string) {
  const region = await screen.findByRole("region", { name: heading });
  return within(region).getByRole("article", { name: label });
}

it.each([
  0, 1, 2, 3, 4, 5,
])("shows the server preview for %s distinct sessions without fetching history", async (count) => {
  const state = structuredClone(board);
  Object.assign(state.cards[0], {
    session_count: count,
    recent_sessions: summaries.slice(0, count),
  });
  const { getCount } = setup(() => Response.json(state), {
    capabilities: [...runsCapability, "project-board-session-summaries"],
  });
  const article = await screen.findByRole("article", { name: "Write notes" });
  expect(article.querySelectorAll(".board-session-preview")).toHaveLength(
    Math.min(count, 3),
  );
  if (count >= 1)
    expect(
      within(article).getByRole("link", {
        name: /Old waiting chat.*waiting for answer/i,
      }),
    ).toHaveAttribute("href", "#/sessions/waiting");
  if (count >= 3) {
    const unavailable = within(article).getByRole("button", {
      name: /Chat unavailable/,
    });
    expect(unavailable).toBeDisabled();
    expect(unavailable).toHaveAttribute(
      "title",
      expect.stringContaining("Chat unavailable"),
    );
    expect(unavailable).toHaveTextContent(/^$/);
    expect(
      within(article).queryByRole("link", { name: /Chat unavailable/ }),
    ).toBeNull();
  }
  if (count >= 4)
    expect(
      within(article).getByRole("button", {
        name: `Show run history (+${count - 3})`,
      }),
    ).toBeVisible();
  expect(getCount(launchPath)).toBe(0);
});

const linkedSessions: components["schemas"]["LinkedSessionSummary"][] = [
  {
    session_id: "linked-waiting",
    available: true,
    latest_at: launchDate,
    origins: ["creation", "take"],
    title: "Waiting linked",
    active_turn_id: "turn",
    waiting_for_user: true,
  },
  {
    session_id: "linked-running",
    available: true,
    latest_at: launchDate,
    origins: ["run"],
    title: "Running linked",
    active_turn_id: "turn",
    waiting_for_user: false,
  },
  {
    session_id: "linked-unavailable",
    available: false,
    latest_at: launchDate,
    origins: ["take_into_chat"],
  },
  {
    session_id: "linked-fourth",
    available: true,
    latest_at: launchDate,
    origins: ["run"],
    title: "Fourth linked",
    active_turn_id: null,
    waiting_for_user: false,
  },
  {
    session_id: "linked-fifth",
    available: true,
    latest_at: launchDate,
    origins: ["creation"],
    title: "Fifth linked",
    active_turn_id: null,
    waiting_for_user: false,
  },
];

it("shows linked-session previews and a deduplicated paginated view with origins while keeping launch history separate", async () => {
  const state = structuredClone(board);
  Object.assign(state.cards[0], {
    session_count: 4,
    recent_sessions: summaries,
    linked_session_count: 5,
    linked_sessions: linkedSessions.slice(0, 3),
  });
  const sessionsPath = `${boardPath}/cards/card/sessions`;
  const history = [
    {
      launch_id: "launch-1",
      session_id: "launch-session",
      task_type: "ideas",
      created_at: launchDate,
      available: true,
      title: "Launch chat",
      result_id: "result-1",
    },
  ];
  const { getCount } = setup(
    (_request, path) =>
      path === sessionsPath
        ? Response.json(
            getCount(sessionsPath) === 1
              ? {
                  items: linkedSessions.slice(0, 3).map((item) => ({
                    ...item,
                    events: [
                      {
                        event_id: `event-${item.session_id}`,
                        origin: item.origins[0],
                        created_at: item.latest_at,
                        message_id: item.available ? "message-1" : null,
                      },
                    ],
                  })),
                  next_cursor: "page-2",
                }
              : {
                  items: linkedSessions.slice(1).map((item) => ({
                    ...item,
                    events: [
                      {
                        event_id: `event-${item.session_id}`,
                        origin: item.origins[0],
                        created_at: item.latest_at,
                        message_id: item.available ? "message-1" : null,
                      },
                    ],
                  })),
                  next_cursor: null,
                },
          )
        : path === launchPath
          ? Response.json({ items: history })
          : Response.json(state),
    {
      capabilities: [
        ...runsCapability,
        "project-board-session-summaries",
        "task-session-links",
        "scenario-runs-ideas",
      ],
    },
  );
  const article = await screen.findByRole("article", { name: "Write notes" });
  expect(
    within(article).queryByRole("button", { name: "Take into chat" }),
  ).toBeNull();
  expect(article.querySelectorAll(".board-session-preview")).toHaveLength(3);
  expect(
    within(article).getByRole("link", {
      name: /Waiting linked.*Created here.*Taken by agent.*waiting for answer/i,
    }),
  ).toHaveAttribute("href", "#/sessions/linked-waiting");
  expect(
    within(article).queryByRole("link", {
      name: /Old waiting chat/,
    }),
  ).toBeNull();
  const overflow = within(article).getByRole("button", {
    name: "Show sessions (+2)",
  });
  overflow.click();
  const section = await within(article).findByRole("region", {
    name: "Sessions",
  });
  await waitFor(() =>
    expect(within(section).getAllByRole("listitem")).toHaveLength(3),
  );
  expect(
    within(section).getByRole("link", {
      name: /Waiting linked.*Created here.*Taken by agent.*waiting for answer/i,
    }),
  ).toHaveTextContent("Waiting linked");
  expect(within(section).getByText("Created here")).toBeVisible();
  expect(within(section).getByText("Taken by agent")).toBeVisible();
  expect(
    within(section).getByRole("img", {
      name: /Chat unavailable.*Taken into chat/,
    }),
  ).toBeVisible();
  expect(
    within(section).queryByRole("link", { name: /Chat unavailable/ }),
  ).toBeNull();
  expect(getCount(launchPath)).toBe(0);
  fireEvent.click(within(section).getByRole("button", { name: "Load more" }));
  await waitFor(() =>
    expect(within(section).getAllByRole("listitem")).toHaveLength(5),
  );
  expect(
    within(section).getByRole("link", { name: /Fourth linked.*Run/i }),
  ).toHaveTextContent("Fourth linked");
  expect(
    within(section).getByRole("link", {
      name: /Fifth linked.*Created here/i,
    }),
  ).toHaveTextContent("Fifth linked");
  expect(getCount(sessionsPath)).toBe(2);

  const user = userEvent.setup();
  await user.click(
    within(article).getByRole("button", { name: "More actions Write notes" }),
  );
  await user.click(screen.getByRole("menuitem", { name: "Previous runs" }));
  const historySection = await within(article).findByRole("region", {
    name: "Previous runs",
  });
  await waitFor(() =>
    expect(
      within(historySection).getByRole("link", { name: /Launch chat/ }),
    ).toBeInTheDocument(),
  );
  expect(within(historySection).getByText("Ideas result")).toBeVisible();
  expect(getCount(launchPath)).toBe(1);
  expect(
    within(article).getByRole("region", { name: "Sessions" }),
  ).toBeVisible();
});

it("prioritizes waiting and running linked sessions before other previews", async () => {
  const state = structuredClone(board);
  Object.assign(state.cards[0], {
    linked_session_count: 4,
    linked_sessions: [
      {
        session_id: "idle",
        available: true,
        latest_at: launchDate,
        origins: ["run"],
        title: "Idle chat",
        active_turn_id: null,
        waiting_for_user: false,
      },
      {
        session_id: "deleted",
        available: false,
        latest_at: launchDate,
        origins: ["run"],
      },
      {
        session_id: "running",
        available: true,
        latest_at: launchDate,
        origins: ["run"],
        title: "Running chat",
        active_turn_id: "turn",
      },
      {
        session_id: "waiting",
        available: true,
        latest_at: launchDate,
        origins: ["take"],
        title: "Waiting chat",
        active_turn_id: "turn",
        waiting_for_user: true,
      },
    ],
  });
  setup(() => Response.json(state), {
    capabilities: [...runsCapability, "task-session-links"],
  });
  const article = await screen.findByRole("article", { name: "Write notes" });
  const previews = article.querySelectorAll(".board-session-preview");
  expect(previews).toHaveLength(3);
  expect(previews[0]).toHaveAttribute("href", "#/sessions/waiting");
  expect(previews[1]).toHaveAttribute("href", "#/sessions/running");
  expect(previews[2]).toHaveAttribute("href", "#/sessions/idle");
  const overflow = within(article).getByRole("button", {
    name: "Show sessions (+1)",
  });
  expect(overflow).toHaveAttribute("title", "Show sessions (+1)");
});

const artifact = (
  id: string,
  patch: Partial<components["schemas"]["TaskArtifactReference"]> = {},
): components["schemas"]["TaskArtifactReference"] => ({
  id,
  kind: "openspec",
  reference: {
    change: "add-greeting",
    archived: false,
    artifact: "tasks",
    section: "2",
  },
  created_at: launchDate,
  status: "available",
  ...patch,
});

it("renders bounded result sheets and output paperclips without fetching history", async () => {
  const state = structuredClone(board);
  Object.assign(state.cards[0], {
    result_count: 2,
    recent_results: [
      {
        id: "new",
        created_at: launchDate,
        outcome: "completed",
        summary_excerpt: "Newest summary",
        author: { kind: "human", id: "reviewer" },
      },
      {
        id: "old",
        created_at: "2026-12-26T12:00:00Z",
        outcome: "failed",
      },
    ],
    output_artifact_count: 3,
    recent_output_artifacts: [
      { result_id: "new", artifact: artifact("out-1") },
      {
        result_id: "new",
        artifact: artifact("out-2", {
          reference: {
            change: "add-greeting",
            archived: false,
            artifact: "design",
          },
        }),
      },
      {
        result_id: "old",
        artifact: artifact("out-3", {
          reference: {
            change: "2026-12-20-finished",
            archived: true,
            artifact: "proposal",
          },
        }),
      },
    ],
  });
  const { getCount } = setup(() => Response.json(state), {
    capabilities: [...runsCapability, "task-result-history"],
  });
  const article = await screen.findByRole("article", { name: "Write notes" });
  expect(article.querySelectorAll(".board-result-preview")).toHaveLength(2);
  expect(article.querySelectorAll(".board-output-preview")).toHaveLength(3);
  expect(within(article).queryByRole("button", { name: /^Show / })).toBeNull();
  const newest = within(article).getByRole("button", {
    name: /Newest summary/,
  });
  expect(newest).toHaveAttribute(
    "title",
    expect.stringContaining("By Human reviewer"),
  );
  expect(newest).toHaveAttribute(
    "title",
    expect.stringContaining(new Date(launchDate).toLocaleString()),
  );
  const failed = within(article).getByRole("button", { name: /Failed/ });
  expect(failed).toHaveAttribute("title", expect.stringContaining("Failed"));
  expect(
    within(article).getByRole("link", {
      name: /add-greeting · Tasks · Section 2/,
    }),
  ).toHaveAttribute(
    "href",
    "#/projects/p/openspec/changes/add-greeting/tasks/2",
  );
  expect(
    within(article).getByRole("link", {
      name: /finished · Proposal · Archived/,
    }),
  ).toHaveAttribute(
    "href",
    "#/projects/p/openspec/archive/2026-12-20-finished/proposal",
  );
  expect(getCount(`${boardPath}/cards/card/results`)).toBe(0);
});

it("keeps legacy previews and launch history without requests to new link endpoints when links are unsupported", async () => {
  const state = structuredClone(board);
  Object.assign(state.cards[0], {
    session_count: 4,
    recent_sessions: summaries,
    linked_session_count: 5,
    linked_sessions: linkedSessions,
  });
  const history = [
    {
      launch_id: "run-1",
      session_id: "launch-session",
      task_type: "task",
      created_at: launchDate,
      available: true,
      title: "Legacy launch",
    },
  ];
  const { fetch, getCount } = setup(
    (_request, path) =>
      path === launchPath
        ? Response.json({ items: history })
        : Response.json(state),
    {
      capabilities: [...runsCapability, "project-board-session-summaries"],
    },
  );
  const article = await screen.findByRole("article", { name: "Write notes" });
  expect(article.querySelectorAll(".board-session-preview")).toHaveLength(3);
  expect(
    within(article).getByRole("link", { name: /Old waiting chat/ }),
  ).toBeVisible();
  expect(
    within(article).queryByRole("link", { name: /Waiting linked/ }),
  ).toBeNull();
  expect(
    within(article).queryByRole("button", { name: "Take into chat" }),
  ).toBeNull();
  fireEvent.click(
    within(article).getByRole("button", { name: "Show run history (+1)" }),
  );
  const section = await within(article).findByRole("region", {
    name: "Previous runs",
  });
  expect(
    await within(section).findByRole("link", { name: /Legacy launch/ }),
  ).toBeVisible();
  expect(getCount(`${boardPath}/cards/card/sessions`)).toBe(0);
  const paths = (fetch.mock.calls as unknown as [Request][]).map(
    ([request]) => new URL(request.url).pathname,
  );
  expect(
    paths.some(
      (path) =>
        path.includes("/board-cards/") ||
        path.endsWith("/tasks") ||
        path.endsWith("/take-into-chat"),
    ),
  ).toBe(false);
  expect(
    within(article).queryByRole("button", { name: /Sessions/ }),
  ).toBeNull();
});

it("puts the named agent marker before the linked sessions", async () => {
  const state = structuredClone(board);
  Object.assign(state.cards[0], {
    taker: { kind: "agent", id: "helper" },
    session_count: 1,
    recent_sessions: summaries.slice(0, 1),
  });
  setup(
    (_, path) =>
      Response.json(
        path === "/v1/agents/helper" ? { name: "Helper Agent" } : state,
      ),
    {
      capabilities: [
        ...runsCapability,
        "agents",
        "project-board-session-summaries",
      ],
    },
  );
  const article = await screen.findByRole("article", { name: "Write notes" });
  const marker = await within(article).findByRole("img", {
    name: "Taken by agent (Helper Agent)",
  });
  expect(marker).toHaveAttribute("title", "Taken by agent (Helper Agent)");
  const sessionLink = within(article).getByRole("link", {
    name: /Old waiting chat/,
  });
  expect(sessionLink).toHaveAttribute("href", "#/sessions/waiting");
  expect(
    marker.compareDocumentPosition(sessionLink) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it.each([
  false,
  true,
])("loads complete history on demand with previews %s", async (preview) => {
  const state = structuredClone(board);
  if (preview)
    Object.assign(state.cards[0], {
      session_count: 5,
      recent_sessions: summaries,
    });
  const history = [
    ...summaries,
    { session_id: "past-1", available: true, created_at: launchDate },
    { session_id: "past-2", available: true, created_at: launchDate },
  ];
  const { getCount } = setup(
    (_request, path) =>
      path === launchPath
        ? Response.json({
            items: history.map((item, index) => ({
              ...item,
              launch_id: `run-${index}`,
              task_type: "task",
            })),
          })
        : Response.json(state),
    {
      capabilities: preview
        ? [...runsCapability, "project-board-session-summaries"]
        : runsCapability,
    },
  );
  await screen.findByRole("article", { name: "Write notes" });
  expect(getCount(launchPath)).toBe(0);
  if (preview) {
    fireEvent.click(
      card().getByRole("button", { name: "Show run history (+2)" }),
    );
  } else {
    const user = userEvent.setup();
    await user.click(
      card().getByRole("button", { name: "More actions Write notes" }),
    );
    await user.click(screen.getByRole("menuitem", { name: "Previous runs" }));
  }
  const section = await card().findByRole("region", { name: "Previous runs" });
  await waitFor(() =>
    expect(within(section).getAllByRole("listitem")).toHaveLength(5),
  );
  expect(within(section).getAllByRole("link")).toHaveLength(4);
  expect(getCount(launchPath)).toBe(1);
});

it("refreshes visible lists and expanded history, and stops after access is revoked", async () => {
  vi.useFakeTimers();
  let hidden = false;
  const visibility = vi
    .spyOn(document, "visibilityState", "get")
    .mockImplementation(() => (hidden ? "hidden" : "visible"));
  let revoked = false;
  const state = structuredClone(board);
  Object.assign(state.cards[0], {
    session_count: 5,
    recent_sessions: summaries,
  });
  const { getCount, cache } = setup(
    (_request, path) =>
      revoked
        ? Response.json({ code: "project_board_unavailable" }, { status: 404 })
        : path === launchPath
          ? Response.json({ items: [] })
          : Response.json(state),
    { capabilities: [...runsCapability, "project-board-session-summaries"] },
  );
  const tick = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  await tick(50);
  expect(getCount(boardPath)).toBe(1);
  fireEvent.click(
    card().getByRole("button", { name: "Show run history (+2)" }),
  );
  await tick(50);
  expect(getCount(launchPath)).toBe(1);
  await tick(BOARD_REFRESH_MS);
  expect(getCount(boardPath)).toBe(2);
  expect(getCount(launchPath)).toBe(2);

  hidden = true;
  focusManager.setFocused(false);
  fireEvent(document, new Event("visibilitychange"));
  await tick(BOARD_REFRESH_MS * 2);
  expect(getCount(boardPath)).toBe(2);
  expect(getCount(launchPath)).toBe(2);

  hidden = false;
  focusManager.setFocused(true);
  fireEvent.focus(window);
  await tick(50);
  expect(getCount(boardPath)).toBe(3);
  expect(getCount(launchPath)).toBe(3);
  fireEvent.click(
    card().getByRole("button", { name: "Show run history (+2)" }),
  );
  revoked = true;
  fireEvent.focus(window);
  await tick(50);
  expect(screen.getByText("Project board unavailable.")).toBeVisible();
  expect(cache.getQueryData(boardKey(baseUrl, "w", "p"))).toBeUndefined();
  await tick(BOARD_REFRESH_MS * 2);
  expect(getCount(boardPath)).toBe(4);
  expect(getCount(launchPath)).toBe(3);
  expect(visibility).toHaveBeenCalled();
});

it("starts with an empty roster, restores focus on Escape, and reconfirms a changed task type", async () => {
  const state = structuredClone(board);
  const launches: components["schemas"]["ProjectBoardCardRunCreate"][] = [];
  const { getCount } = setup(
    async (request, path) => {
      if (path === "/v1/agents")
        return Response.json({
          items: [
            { id: "agent", name: "Writer", archived: false },
            { id: "old", name: "Archived", archived: true },
            {
              id: "foreign",
              name: "Outside workspace",
              workspace_id: "other",
              archived: false,
            },
          ],
          next_cursor: null,
        });
      if (path === "/v1/roles")
        return Response.json({
          items: [{ id: "reader", name: "Reader", archived: false }],
          next_cursor: null,
        });
      if (path === launchPath && request.method === "POST") {
        launches.push(await request.json());
        if (launches.length === 1) {
          state.cards[0].task_type = "bug";
          return Response.json(
            { code: "project_board_task_type_conflict" },
            { status: 409 },
          );
        }
        return Response.json({ session_id: "new-session" }, { status: 201 });
      }
      if (path === `${boardPath}/cards/card`)
        return Response.json(state.cards[0]);
      return Response.json(state);
    },
    { capabilities: [...runsCapability, "session-roles"] },
  );
  const user = userEvent.setup();
  const trigger = await screen.findByRole("button", { name: "Run" });
  await user.click(trigger);
  let modal = within(screen.getByRole("dialog", { name: "Run “Write notes”" }));
  expect(modal.getByRole("button", { name: "Run" })).toBeDisabled();
  await user.click(await modal.findByRole("button", { name: "Add agent" }));
  expect(
    modal.getAllByRole("option").map((option) => option.textContent),
  ).toEqual(["Writer"]);
  await user.keyboard("{Escape}");
  await waitFor(() => expect(trigger).toHaveFocus());
  expect(launches).toHaveLength(0);
  await user.click(trigger);
  modal = within(screen.getByRole("dialog"));
  expect(modal.queryByRole("combobox", { name: "Agent" })).toBeNull();
  await user.click(await modal.findByRole("button", { name: "Add agent" }));
  fireEvent.click(modal.getByText("Roles", { exact: true }));
  await user.click(await modal.findByRole("checkbox", { name: "Reader" }));
  const confirm = modal.getByRole("button", { name: "Run" });
  fireEvent.click(confirm);
  fireEvent.click(confirm);
  expect(
    await modal.findByText("Type for this launch: Bug"),
  ).toBeInTheDocument();
  expect(launches).toHaveLength(1);
  expect(getCount(`${boardPath}/cards/card`)).toBe(1);
  expect(modal.getByLabelText("Reader")).toBeChecked();
  await user.click(confirm);
  await waitFor(() =>
    expect(window.location.hash).toBe("#/sessions/new-session"),
  );
  expect(launches[0]).toMatchObject({
    task_type: "task",
    agent_id: "agent",
    session_role_ids: ["reader"],
  });
  expect(launches[1]).toMatchObject({
    task_type: "bug",
    agent_id: "agent",
    session_role_ids: ["reader"],
  });
  expect(launches[0].launch_id).not.toBe(launches[1].launch_id);
});

it("locks blocked cards with every blocker, keeps Finish, and orders free cards first", async () => {
  const blockers = [
    { id: "prereq-1", title: "First prerequisite", column_id: "back" },
    { id: "prereq-2", title: "Second prerequisite", column_id: "doing" },
  ];
  const state: BoardSnapshot = {
    ...board,
    cards: [
      {
        id: "blocked",
        column_id: "back",
        title: "Blocked work",
        description: "Wait for both",
        taker: null,
        task_type: "task",
        active_workers: [
          {
            id: "worker",
            origin: "take",
            started_at: launchDate,
            actor: { kind: "human", id: "local-human" },
            scenario_controlled: false,
          },
        ],
        result_count: 0,
        relations: [
          {
            id: "relation",
            kind: "depends_on",
            direction: "depends_on",
            peer: {
              id: "prereq-1",
              title: "First prerequisite",
              column_id: "back",
            },
            reason: "Needed for the plan.",
            created_at: launchDate,
          },
        ],
        blockers,
      },
      {
        id: "free",
        column_id: "back",
        title: "Free work",
        description: null,
        taker: null,
        task_type: "task",
      },
    ],
  };
  setup(
    async (request) => {
      if (request.method === "GET") return Response.json(state);
      return Response.json({});
    },
    { capabilities: ["task-result-history", "task-relations"] },
  );

  const blocked = within(
    await screen.findByRole("article", { name: "Blocked work" }),
  );
  expect(
    blocked.getByRole("link", { name: "First prerequisite" }),
  ).toBeTruthy();
  expect(
    blocked.getByRole("link", { name: "Second prerequisite" }),
  ).toBeTruthy();
  expect(blocked.getByRole("button", { name: "Take" })).toBeDisabled();
  expect(blocked.getByRole("button", { name: "Finish" })).toBeEnabled();
  expect(
    column("Backlog")
      .getAllByRole("article")
      .map((item) => item.getAttribute("aria-label")),
  ).toEqual(["Free work", "Blocked work"]);
});

it("keeps relation and artifact controls absent on older servers", async () => {
  const state = structuredClone(board);
  state.cards[0].input_artifacts = [
    {
      id: "input-1",
      kind: "openspec",
      reference: { change: "add-greeting", archived: false },
      created_at: launchDate,
      status: "available",
    },
  ];
  setup(async (request) => {
    if (request.method === "GET") return Response.json(state);
    return Response.json({});
  });
  const article = await screen.findByRole("article", { name: "Write notes" });
  expect(within(article).queryByRole("note")).toBeNull();
  expect(within(article).queryByRole("button", { name: /Links/ })).toBeNull();
  expect(
    within(article).queryByRole("button", { name: /Artifacts/ }),
  ).toBeNull();
});

it("groups card inputs and per-result outputs and links exact OpenSpec selections", async () => {
  const state = structuredClone(board);
  state.cards[0].input_artifacts = [
    {
      id: "input-1",
      kind: "openspec",
      reference: {
        change: "add-greeting",
        archived: false,
        artifact: "tasks",
        section: "2",
      },
      created_at: launchDate,
      section_heading: "2. Verify greeting",
      status: "available",
    },
  ];
  state.cards[0].result_count = 1;
  setup(
    async (request, path) => {
      if (path.endsWith("/cards/card/results")) {
        return Response.json({
          items: [
            {
              id: "result-1",
              created_at: launchDate,
              outcome: "completed",
              output_artifacts: [
                {
                  id: "output-1",
                  kind: "openspec",
                  reference: {
                    change: "2026-12-20-add-greeting",
                    archived: true,
                    artifact: "specs",
                    capability: "greeting",
                  },
                  created_at: launchDate,
                  status: "unavailable",
                },
              ],
            },
          ],
          next_cursor: null,
        });
      }
      if (request.method === "GET") return Response.json(state);
      return Response.json({});
    },
    { capabilities: ["task-result-history", "task-artifact-references"] },
  );

  const article = within(
    await screen.findByRole("article", { name: "Write notes" }),
  );
  fireEvent.click(article.getByRole("button", { name: "Artifacts (1)" }));
  expect(
    article.getByRole("link", { name: /Tasks · 2\. Verify greeting/ }),
  ).toHaveAttribute(
    "href",
    "#/projects/p/openspec/changes/add-greeting/tasks/2",
  );

  fireEvent.click(article.getByRole("button", { name: "Results" }));
  expect(await article.findByText("Artifact outputs")).toBeVisible();
  expect(article.getByText("Specs · greeting")).toBeVisible();
  expect(article.getByText("Unavailable")).toBeVisible();
});
