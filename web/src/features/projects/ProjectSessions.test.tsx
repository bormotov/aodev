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
import example from "../../../../api/examples/session.example.json";
import { createApi } from "../../api/client";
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
        connection={connection}
        project={project}
        api={createApi(connection.baseUrl, "", () => {})}
      />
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
