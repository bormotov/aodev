// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import example from "../../../../api/examples/session.example.json";
import { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { ProjectSessions } from "./ProjectSessions";

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: ["projects", "agents", "session-project-move"],
  active_workspace_id: "workspace",
};
const project = {
  id: "p",
  name: "Atlas",
  workspace_id: "workspace",
  directory: null,
};
const session = {
  ...example,
  id: "session",
  title: "Group conversation",
  project_id: project.id,
  active_turn_id: "turn",
  waiting_for_user: true,
  session_participants: [
    { kind: "user", id: "user", display_name: "Hidden human" },
    {
      kind: "agent",
      id: "member-1",
      agent_id: "agent",
      display_name: "Writer",
    },
    {
      kind: "agent",
      id: "member-2",
      agent_id: "agent",
      display_name: "Reviewer",
    },
  ],
};

function setup(
  handler: (request: Request, url: URL) => Response | Promise<Response>,
  capabilities = connection.capabilities,
  extra?: ReactNode,
) {
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/projects"))
      return Response.json({ items: [project], next_cursor: null });
    return handler(request, url);
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <ProjectSessions
        connection={{ ...connection, capabilities }}
        project={project}
        api={createApi(connection.baseUrl, "", () => {})}
      />
      {extra}
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("paginates within the project, sorts linked agents by name and retries a failed later page", async () => {
  let fail = true;
  const cursors: (string | null)[] = [];
  setup((_request, url) => {
    expect(url.searchParams.get("project_id")).toBe("p");
    const cursor = url.searchParams.get("cursor");
    cursors.push(cursor);
    if (!cursor)
      return Response.json({ items: [session], next_cursor: "next" });
    if (fail) return Response.json({ code: "oops" }, { status: 500 });
    return Response.json({
      items: [
        session,
        {
          ...session,
          id: "older",
          title: "Older conversation",
          waiting_for_user: false,
        },
        { ...session, id: "other", project_id: "other", title: "Unrelated" },
      ],
      next_cursor: null,
    });
  });
  expect(screen.getByText("Loading sessions…")).toBeInTheDocument();
  const row = await screen.findByRole("row", { name: /Group conversation/ });
  const agentCell = within(row).getAllByRole("cell")[1];
  expect(agentCell.textContent).toBe("Reviewer, Writer");
  expect(
    within(agentCell)
      .getAllByRole("link")
      .map((link) => [link.textContent, link.getAttribute("href")]),
  ).toEqual([
    ["Reviewer", "#/agents/agent"],
    ["Writer", "#/agents/agent"],
  ]);
  expect(within(row).queryByText("Hidden human")).not.toBeInTheDocument();
  expect(within(row).getByText("4 messages")).toBeInTheDocument();
  expect(within(row).getByText(/waiting/i)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "New chat" })).toHaveAttribute(
    "href",
    "#/new/p",
  );
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(row).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(
    await screen.findByRole("link", { name: "Older conversation" }),
  ).toHaveAttribute("href", "#/sessions/older");
  expect(
    screen.getAllByRole("link", { name: "Group conversation" }),
  ).toHaveLength(1);
  expect(screen.queryByText("Unrelated")).not.toBeInTheDocument();
  expect(cursors).toEqual([null, "next", "next"]);
});

it("keeps a row until a move is confirmed and then shows the empty state", async () => {
  const user = userEvent.setup();
  let moved = false;
  let confirmMove: (() => void) | undefined;
  setup(async (request) => {
    if (request.method === "PATCH") {
      expect(await request.json()).toEqual({ project_id: null });
      await new Promise<void>((resolve) => {
        confirmMove = resolve;
      });
      moved = true;
      return Response.json({ ...session, project_id: null });
    }
    return Response.json({ items: moved ? [] : [session], next_cursor: null });
  });
  await user.click(
    await screen.findByRole("button", {
      name: /More actions.*Group conversation/i,
    }),
  );
  const move = await screen.findByRole("menuitem", { name: "Move to" });
  move.focus();
  await user.keyboard("{ArrowRight}");
  await user.click(await screen.findByRole("menuitem", { name: "No project" }));
  expect(
    screen.getByRole("link", { name: "Group conversation" }),
  ).toBeInTheDocument();
  expect(confirmMove).toBeDefined();
  confirmMove?.();
  expect(await screen.findByText("No sessions yet.")).toBeInTheDocument();
  expect(
    screen.queryByRole("link", { name: "Group conversation" }),
  ).not.toBeInTheDocument();
});

function QueryReadCounter({
  name,
  counts,
}: {
  name: string;
  counts: Record<string, number>;
}) {
  useQuery({
    queryKey: [name, "probe"],
    queryFn: async () => {
      counts[name] = (counts[name] ?? 0) + 1;
      return name;
    },
  });
  return null;
}

it("refreshes task links and board session data after a confirmed move", async () => {
  const user = userEvent.setup();
  let moved = false;
  let confirmMove: (() => void) | undefined;
  const counts: Record<string, number> = {};
  setup(
    async (request) => {
      if (request.method === "PATCH") {
        expect(await request.json()).toEqual({ project_id: null });
        await new Promise<void>((resolve) => {
          confirmMove = resolve;
        });
        moved = true;
        return Response.json({ ...session, project_id: null });
      }
      return Response.json({
        items: [
          {
            ...session,
            task_link_count: 1,
            linked_tasks: [taskLink()],
          },
        ].slice(0, moved ? 0 : 1),
        next_cursor: null,
      });
    },
    linkedCapabilities,
    <>
      <QueryReadCounter name="session-tasks" counts={counts} />
      <QueryReadCounter name="project-board" counts={counts} />
    </>,
  );
  await waitFor(() =>
    expect(counts).toEqual({ "session-tasks": 1, "project-board": 1 }),
  );
  await user.click(
    await screen.findByRole("button", {
      name: /More actions.*Group conversation/i,
    }),
  );
  const move = await screen.findByRole("menuitem", { name: "Move to" });
  move.focus();
  await user.keyboard("{ArrowRight}");
  await user.click(await screen.findByRole("menuitem", { name: "No project" }));
  expect(confirmMove).toBeDefined();
  confirmMove?.();
  await waitFor(() =>
    expect(counts["session-tasks"]).toBeGreaterThanOrEqual(2),
  );
  await waitFor(() =>
    expect(counts["project-board"]).toBeGreaterThanOrEqual(2),
  );
});

const linkedCapabilities = [...connection.capabilities, "task-session-links"];

function taskLink(
  overrides: Partial<components["schemas"]["LinkedTaskSummary"]> = {},
): components["schemas"]["LinkedTaskSummary"] {
  return {
    card_id: "card-a",
    project_id: "p",
    available: true,
    latest_at: "2026-12-27T12:00:00Z",
    origins: ["creation", "take"],
    title: "Cross project task",
    task_type: "bug",
    column_label: "In progress",
    ...overrides,
  };
}

it("keeps the legacy Sessions table without Tasks requests when links are unsupported", async () => {
  const seen: string[] = [];
  setup((_request, url) => {
    seen.push(url.pathname + url.search);
    return Response.json({
      items: [
        {
          ...session,
          task_link_count: 1,
          linked_tasks: [taskLink()],
        },
      ],
      next_cursor: null,
    });
  });
  const row = await screen.findByRole("row", { name: /Group conversation/ });
  expect(
    within(row).queryByRole("link", { name: /Cross project task/ }),
  ).toBeNull();
  expect(screen.queryByRole("columnheader", { name: "Tasks" })).toBeNull();
  expect(seen.some((path) => path.includes("/tasks"))).toBe(false);
});

it("adds a Tasks column with empty cells, single links and accessible overflow", async () => {
  const user = userEvent.setup();
  const tasks = [
    taskLink(),
    taskLink({
      card_id: "card-b",
      project_id: "other",
      task_type: "feature",
      title: "Other board task",
      column_label: "Done",
      origins: ["run"],
    }),
    taskLink({
      card_id: "card-c",
      task_type: "task",
      title: "Third task",
      available: false,
      column_label: undefined,
      origins: ["take_into_chat"],
    }),
    taskLink({
      card_id: "card-d",
      task_type: "improvement",
      title: "Fourth task",
      origins: ["creation", "take", "run", "take_into_chat"],
    }),
  ];
  const allTasks = [...tasks].map((task, index) => ({
    ...task,
    events: [
      {
        event_id: `event-${index}`,
        origin: task.origins[0] ?? "run",
        created_at: task.latest_at,
        message_id: task.available ? `message-${index}` : null,
      },
    ],
  }));
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname === "/v1/sessions") {
      return Response.json({
        items: [
          {
            ...session,
            id: "empty",
            title: "No tasks",
            task_link_count: 0,
            linked_tasks: [],
          },
          {
            ...session,
            id: "single",
            title: "Single task",
            task_link_count: 1,
            linked_tasks: [tasks[0]],
          },
          {
            ...session,
            id: "many",
            title: "Many tasks",
            task_link_count: 4,
            linked_tasks: tasks.slice(0, 3),
          },
          {
            ...session,
            id: "unavailable-single",
            title: "Unavailable single",
            task_link_count: 1,
            linked_tasks: [tasks[2]],
          },
        ],
        next_cursor: null,
      });
    }
    if (url.pathname === "/v1/sessions/many/tasks") {
      const cursor = url.searchParams.get("cursor");
      return Response.json(
        cursor
          ? { items: allTasks.slice(2), next_cursor: null }
          : { items: allTasks.slice(0, 2), next_cursor: "page-2" },
      );
    }
    return Response.json({ code: "unexpected" }, { status: 500 });
  });
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <ProjectSessions
        connection={{ ...connection, capabilities: linkedCapabilities }}
        project={project}
        api={createApi(connection.baseUrl, "", () => {})}
      />
    </QueryClientProvider>,
  );
  expect(
    await screen.findByRole("columnheader", { name: "Tasks" }),
  ).toBeInTheDocument();
  const emptyRow = await screen.findByRole("row", { name: /No tasks/ });
  expect(within(emptyRow).getAllByRole("cell")[4]).toBeEmptyDOMElement();
  const singleRow = screen.getByRole("row", { name: /Single task/ });
  const single = within(singleRow).getByRole("link", {
    name: /Bug · Cross project task/,
  });
  expect(single).toHaveAttribute("href", "#/projects/p/board/cards/card-a");
  expect(single).toHaveAttribute(
    "title",
    "Cross project task · In progress · Created here · Taken by agent",
  );
  expect(single).toHaveTextContent("Cross project task");
  expect(single).not.toHaveTextContent("Bug ·");
  expect(single.querySelector(".linked-task-single-icon")).toHaveAttribute(
    "title",
    "Bug",
  );
  const navigation = vi.fn();
  single.addEventListener("click", (event) => {
    event.preventDefault();
    navigation();
  });
  await user.click(single);
  expect(navigation).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(fetch).not.toHaveBeenCalledWith(
    expect.objectContaining({ method: "PATCH" }),
  );

  const unavailableRow = screen.getByRole("row", {
    name: /Unavailable single/,
  });
  expect(
    within(unavailableRow).getByRole("img", {
      name: /Task unavailable · Taken into chat/,
    }),
  ).toBeVisible();
  expect(
    within(unavailableRow).queryByRole("link", { name: /Task unavailable/ }),
  ).toBeNull();

  const manyRow = screen.getByRole("row", { name: /Many tasks/ });
  const cross = within(manyRow).getByRole("link", {
    name: /Other board task · Done · Run/,
  });
  expect(cross).toHaveAttribute("href", "#/projects/other/board/cards/card-b");
  const unavailable = within(manyRow).getByRole("button", {
    name: /Task unavailable · Taken into chat/,
  });
  expect(unavailable).toBeDisabled();
  const overflow = within(manyRow).getByRole("button", {
    name: "Show all linked tasks (+1)",
  });
  overflow.focus();
  await user.keyboard("{Enter}");
  for (const label of [
    /Cross project task · In progress · Created here · Taken by agent/,
    /Other board task · Done · Run/,
    /Task unavailable · Taken into chat/,
    /Fourth task · In progress · Created here · Taken by agent · Run · Taken into chat/,
  ]) {
    expect(await screen.findAllByText(label)).not.toHaveLength(0);
  }
  expect(
    await screen.findByRole("menuitem", { name: /Fourth task/ }),
  ).toBeInTheDocument();
  expect(
    screen
      .getAllByRole("menuitem")
      .find((item) => item.textContent?.includes("Fourth task")),
  ).toHaveAttribute("href", "#/projects/p/board/cards/card-d");
  const calls = (fetch.mock.calls as unknown as [Request][]).map(
    ([request]) => new URL(request.url),
  );
  expect(
    calls.filter((url) => url.pathname === "/v1/sessions/many/tasks"),
  ).toHaveLength(2);
  expect(fetch).not.toHaveBeenCalledWith(
    expect.objectContaining({ method: "PATCH" }),
  );
});
