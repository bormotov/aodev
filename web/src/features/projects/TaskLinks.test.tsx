// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import {
  LinkedTaskLinks,
  linkedOriginLabels,
  SessionTasksCell,
} from "./TaskLinks";

const baseUrl = "https://example.test/v1";
const connection = {
  baseUrl,
  capabilities: ["task-session-links"],
};

type TaskSummary = components["schemas"]["LinkedTaskSummary"];

function task(
  index: number,
  overrides: Partial<TaskSummary> = {},
): TaskSummary {
  return {
    card_id: `card-${index}`,
    project_id: "p1",
    available: true,
    latest_at: "2026-12-27T12:00:00Z",
    origins: ["creation", "take"],
    title: `Task ${index}`,
    task_type: "bug",
    column_label: "In progress",
    ...overrides,
  };
}

function renderLinks(
  session: {
    project_id: string | null;
    task_link_count?: number;
    linked_tasks?: TaskSummary[];
  },
  options: { panelBoardAvailable?: boolean; workspaceId?: string | null } = {},
) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={cache}>
      <LinkedTaskLinks
        api={createApi(baseUrl, "", () => {})}
        connection={connection}
        sessionId="s1"
        session={session}
        workspaceId={options.workspaceId ?? "workspace"}
        panelBoardAvailable={options.panelBoardAvailable ?? true}
      />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("deduplicates origin labels and renders nothing for zero tasks", () => {
  expect(linkedOriginLabels(["run", "creation", "run", "take"])).toEqual([
    "Run",
    "Created here",
    "Taken by agent",
  ]);
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  renderLinks({ project_id: "p1", task_link_count: 0, linked_tasks: [] });
  expect(screen.queryByRole("toolbar", { name: "Tasks" })).toBeNull();
  expect(fetch).not.toHaveBeenCalled();
});

it("links same-project tasks into the owning panel route with title, status and origin hints", () => {
  vi.stubGlobal("fetch", vi.fn());
  renderLinks({
    project_id: "p1",
    task_link_count: 1,
    linked_tasks: [task(1, { title: "Fix login" })],
  });
  const toolbar = screen.getByRole("toolbar", { name: "Tasks" });
  const link = within(toolbar).getByRole("link", {
    name: "Fix login · In progress · Created here · Taken by agent",
  });
  expect(link).toHaveAttribute(
    "href",
    "#/sessions/s1/panel/board/projects/p1/cards/card-1",
  );
  expect(link).toHaveAttribute(
    "title",
    "Fix login · In progress · Created here · Taken by agent",
  );
  expect(link.querySelector(".material-symbol")).toBeInTheDocument();
});

it("opens cross-project, projectless and unavailable tasks in the owning full board or disabled state", () => {
  vi.stubGlobal("fetch", vi.fn());
  renderLinks(
    {
      project_id: "p1",
      task_link_count: 3,
      linked_tasks: [
        task(1, {
          project_id: "p2",
          title: "External task",
          column_label: "Done",
          origins: ["run"],
        }),
        task(2, {
          title: "Panel disabled",
          task_type: "feature",
          column_label: "Done",
          origins: ["take_into_chat"],
        }),
        task(3, {
          available: false,
          title: undefined,
          task_type: undefined,
          column_label: undefined,
          origins: ["take"],
        }),
      ],
    },
    { panelBoardAvailable: false },
  );
  const toolbar = screen.getByRole("toolbar", { name: "Tasks" });
  expect(
    within(toolbar).getByRole("link", {
      name: "External task · Done · Run",
    }),
  ).toHaveAttribute("href", "#/projects/p2/board/cards/card-1");
  expect(
    within(toolbar).getByRole("link", {
      name: "Panel disabled · Done · Taken into chat",
    }),
  ).toHaveAttribute("href", "#/projects/p1/board/cards/card-2");
  const unavailable = within(toolbar).getByRole("button", {
    name: "Task unavailable · Taken by agent",
  });
  expect(unavailable).toBeDisabled();
  expect(unavailable).toHaveAttribute(
    "title",
    "Task unavailable · Taken by agent",
  );

  cleanup();
  renderLinks({
    project_id: null,
    task_link_count: 1,
    linked_tasks: [task(4, { project_id: "p1", title: "After detach" })],
  });
  expect(
    screen.getByRole("link", {
      name: "After detach · In progress · Created here · Taken by agent",
    }),
  ).toHaveAttribute("href", "#/projects/p1/board/cards/card-4");
});

it("shows three task icons and a keyboard-accessible +N menu listing every linked task", async () => {
  const user = userEvent.setup();
  const all = [
    task(1, { title: "First task" }),
    task(2, { title: "Second task", task_type: "feature" }),
    task(3, { title: "Third task", column_label: "Done" }),
    task(4, { title: "Fourth task", origins: ["run"] }),
    task(5, { title: "Fifth task", origins: ["take_into_chat"] }),
  ];
  const seen: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      seen.push(`${url.pathname}${url.search}`);
      expect(url.pathname).toBe("/v1/sessions/s1/tasks");
      const cursor = url.searchParams.get("cursor");
      return Response.json(
        cursor
          ? { items: all.slice(3), next_cursor: null }
          : { items: all.slice(0, 3), next_cursor: "page-2" },
      );
    }),
  );
  renderLinks({
    project_id: "p1",
    task_link_count: 5,
    linked_tasks: all.slice(0, 3),
  });
  const toolbar = screen.getByRole("toolbar", { name: "Tasks" });
  expect(within(toolbar).getAllByRole("link")).toHaveLength(3);
  const overflow = within(toolbar).getByRole("button", {
    name: "Show all linked tasks (+2)",
  });
  overflow.focus();
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("menu")).toBeInTheDocument();
  const item = await screen.findByRole("menuitem", {
    name: "Fifth task · In progress · Taken into chat",
  });
  expect(item).toHaveAttribute(
    "href",
    "#/sessions/s1/panel/board/projects/p1/cards/card-5",
  );
  expect(
    screen.getByRole("menuitem", {
      name: "Fourth task · In progress · Run",
    }),
  ).toHaveAttribute(
    "href",
    "#/sessions/s1/panel/board/projects/p1/cards/card-4",
  );
  expect(
    screen.getByRole("menuitem", {
      name: "First task · In progress · Created here · Taken by agent",
    }),
  ).toHaveAttribute(
    "href",
    "#/sessions/s1/panel/board/projects/p1/cards/card-1",
  );
  expect(seen).toEqual([
    "/v1/sessions/s1/tasks",
    "/v1/sessions/s1/tasks?cursor=page-2",
  ]);
});

it("opens the +N overflow menu from a touch pointer activation", async () => {
  const all = [1, 2, 3, 4].map((index) =>
    task(index, { title: `Touch task ${index}` }),
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ items: all, next_cursor: null })),
  );
  renderLinks({
    project_id: "p1",
    task_link_count: 4,
    linked_tasks: all.slice(0, 3),
  });
  const overflow = screen.getByRole("button", {
    name: "Show all linked tasks (+1)",
  });
  fireEvent.pointerDown(overflow, {
    button: 0,
    pointerType: "touch",
    ctrlKey: false,
  });
  expect(await screen.findByRole("menu")).toBeInTheDocument();
  expect(
    await screen.findByRole("menuitem", { name: /Touch task 4/ }),
  ).toBeInTheDocument();
});

it("keeps the table tasks cell compact and its links outside row actions", () => {
  vi.stubGlobal("fetch", vi.fn());
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const { container } = render(
    <QueryClientProvider client={cache}>
      <SessionTasksCell
        api={createApi(baseUrl, "", () => {})}
        connection={connection}
        session={{
          id: "s1",
          task_link_count: 1,
          linked_tasks: [task(7, { title: "Only task", origins: ["run"] })],
        }}
        workspaceId="workspace"
      />
    </QueryClientProvider>,
  );
  const link = screen.getByRole("link", {
    name: "Bug · Only task · In progress · Run",
  });
  expect(link).toHaveAttribute("href", "#/projects/p1/board/cards/card-7");
  expect(link).toHaveTextContent("Only task");
  expect(link).not.toHaveTextContent("Bug ·");
  expect(link.querySelector(".linked-task-single-icon")).toHaveAttribute(
    "title",
    "Bug",
  );
  expect(container.querySelector("button")).toBeNull();
});
