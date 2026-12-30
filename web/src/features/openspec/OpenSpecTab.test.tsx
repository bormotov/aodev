// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import { resolveRoute, routeHref } from "../../app/routes";
import { OpenSpecTab } from "./OpenSpecTab";
import { ProjectOpenSpecView } from "./ProjectOpenSpecView";
import { openspecArchiveKey, openspecStateKey } from "./queries";

type State = components["schemas"]["OpenSpecState"];
type Detail = components["schemas"]["OpenSpecChangeDetail"];

const connection = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: ["projects", "session-panel", "openspec"],
  active_workspace_id: "workspace-a",
};
const workspaceId = connection.active_workspace_id;
const projectId = "project-a";
const base = `/v1/workspaces/${workspaceId}/projects/${projectId}/openspec`;
const changePath = `${base}/changes/${encodeURIComponent("add greeting")}`;
const archivedPath = `${base}/archive/${encodeURIComponent("old change")}`;

const state: State = {
  compatibility: {
    supported: true,
    version: "2.5.0",
    install_scope: "standalone",
    supported_range: ">=2.5.0 <2.6.0",
  },
  changes: [
    {
      name: "add greeting",
      modified_at: null,
      schema: "spec-driven",
      artifacts: [
        { id: "proposal", present: true, status: "done" },
        { id: "specs", present: true, status: "done" },
        { id: "design", present: false, status: "pending" },
        { id: "tasks", present: true, status: "done" },
      ],
      completed_tasks: 2,
      total_tasks: 3,
    },
  ],
  actions: [
    { id: "apply", label: "Apply", command: "/opsx-apply", available: true },
    {
      id: "archive",
      label: "Archive",
      command: "/opsx-archive",
      available: false,
      reason: "No command template named opsx-archive.",
    },
  ],
};

const detail: Detail = {
  name: "add greeting",
  modified_at: null,
  schema: "spec-driven",
  created: "2026-12-09",
  goal: "Add a greeting",
  skip_specs: true,
  artifacts: [
    { id: "proposal", present: true, status: "done" },
    { id: "specs", present: false, status: "skipped" },
    { id: "design", present: false, status: "pending" },
    { id: "tasks", present: true, status: "done" },
  ],
  tasks: [
    { text: "First step", completed: true, line: 1 },
    { text: "Second step", completed: false, line: 2 },
  ],
  completed_tasks: 1,
  total_tasks: 2,
  delta_capabilities: [],
};

const archive: components["schemas"]["OpenSpecArchive"] = {
  changes: [
    {
      name: "old change",
      modified_at: null,
      schema: "spec-driven",
      artifacts: [],
      completed_tasks: 1,
      total_tasks: 1,
    },
  ],
};

const archivedDetail: Detail = {
  ...detail,
  name: "old change",
  skip_specs: false,
  tasks: [{ text: "Done", completed: true, line: 1 }],
};

function json(body: unknown, status = 200) {
  return Response.json(body, { status });
}

function standard(url: URL): Response {
  switch (url.pathname) {
    case base:
      return json(state);
    case `${base}/archive`:
      return json(archive);
    case changePath:
      return json(detail);
    case archivedPath:
      return json(archivedDetail);
    case `${changePath}/artifacts/proposal`:
      return json({ path: "proposal.md", text: "# Proposal\n\nAdd it." });
    case `${changePath}/artifacts/tasks`:
      return json({
        path: "tasks.md",
        text: "- [ ] First step\n- [ ] Second step\n",
      });
    case `${archivedPath}/artifacts/proposal`:
      return json({ path: "proposal.md", text: "# Archived proposal" });
    case `${archivedPath}/artifacts/tasks`:
      return json({ path: "tasks.md", text: "- [ ] Done\n" });
    default:
      return json({ code: "not_found", title: "Not found" }, 404);
  }
}

function setup(
  handler: (url: URL) => Response | Promise<Response> = standard,
  changeName?: string,
  inProject = false,
) {
  const fetch = vi.fn(async (request: Request) =>
    handler(new URL(request.url)),
  );
  vi.stubGlobal("fetch", fetch);
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const submitText = vi.fn();
  const props = {
    connection,
    workspaceId,
    projectId,
    changeName,
    changeHref: (name: string) =>
      inProject
        ? routeHref({
            name: "project-workspace",
            projectId,
            tab: "openspec",
            changeName: name,
          })
        : `#/sessions/s1/panel/openspec/changes/${encodeURIComponent(name)}`,
    openspecHref: inProject
      ? routeHref({ name: "project-workspace", projectId, tab: "openspec" })
      : "#/sessions/s1/panel/openspec",
    onUnauthorized: vi.fn(),
  };
  render(
    <QueryClientProvider client={cache}>
      {inProject ? (
        <ProjectOpenSpecView {...props} />
      ) : (
        <OpenSpecTab
          {...props}
          projectName="Research"
          submitText={submitText}
        />
      )}
    </QueryClientProvider>,
  );
  return { submitText, fetch, cache };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("lists changes with task progress and artifact presence", async () => {
  setup();
  expect(await screen.findByText("add greeting")).toBeInTheDocument();
  expect(screen.getByText("2 of 3 tasks")).toBeInTheDocument();
  expect(screen.getAllByText("Proposal").length).toBeGreaterThan(0);
});

it("shows an empty state and retries a failed load", async () => {
  let fail = true;
  setup((url) => {
    if (url.pathname === base)
      return fail
        ? json({ code: "boom" }, 500)
        : json({ ...state, changes: [] });
    return standard(url);
  });
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No changes in flight.")).toBeInTheDocument();
});

it("renders a selected change with tasks, skipped specs and unknown schema", async () => {
  setup((url) => {
    if (url.pathname === changePath)
      return json({
        ...detail,
        schema: "custom",
        artifacts: detail.artifacts.map((item) => ({
          ...item,
          status: "unknown",
        })),
      });
    return standard(url);
  }, "add greeting");
  expect(
    await screen.findByRole("heading", { name: "add greeting" }),
  ).toBeInTheDocument();
  expect(screen.queryByText("First step")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: /Tasks/ }));
  expect(await screen.findByText("First step")).toBeInTheDocument();
  expect(screen.getByText("Second step")).toBeInTheDocument();
  const taskBoxes = Array.from(
    document.querySelectorAll<HTMLInputElement>(
      ".openspec-artifact input[type='checkbox']",
    ),
  );
  expect(taskBoxes.map((box) => box.checked)).toEqual([true, false]);
  expect(taskBoxes.every((box) => box.disabled)).toBe(true);
  expect(screen.getAllByText("Specs").length).toBeGreaterThan(0);
  expect(screen.getAllByText("unknown").length).toBeGreaterThan(0);
});

it.each([
  false,
  true,
])("reports compatibility errors (project=%s)", async (inProject) => {
  setup(
    (url) =>
      url.pathname === base
        ? Response.json(
            {
              status: 409,
              code: "openspec_version_unsupported",
              title: "OpenSpec version unsupported",
              detail:
                "OpenSpec CLI version 1.16.1 is outside the supported range >=2.5.0 <2.6.0.",
            },
            {
              status: 409,
              headers: { "Content-Type": "application/problem+json" },
            },
          )
        : standard(url),
    undefined,
    inProject,
  );
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/1\.16\.1/);
  expect(alert).toHaveTextContent(/>=2\.5\.0 <2\.6\.0/);
});

it("shows an unavailable project without requests", () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <OpenSpecTab
        connection={connection}
        workspaceId="other-workspace"
        projectId={projectId}
        changeHref={() => "#"}
        openspecHref="#"
        submitText={vi.fn()}
        onUnauthorized={vi.fn()}
      />
    </QueryClientProvider>,
  );
  expect(
    screen.getByText(/OpenSpec support is unavailable/),
  ).toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
});

it("submits available actions and explains unavailable ones", async () => {
  const { submitText } = setup();
  const apply = await screen.findByRole("button", { name: "Apply" });
  fireEvent.click(apply);
  expect(submitText).toHaveBeenCalledWith("/opsx-apply");
  const archiveButton = screen.getByRole("button", { name: "Archive" });
  expect(archiveButton).toBeDisabled();
  expect(
    screen.getByText(/No command template named opsx-archive/),
  ).toBeInTheDocument();
});

it("appends the selected change to change actions", async () => {
  const { submitText } = setup(standard, "add greeting");
  const apply = await screen.findByRole("button", { name: "Apply" });
  expect(apply).toHaveAttribute("title", "Apply: /opsx-apply add greeting");
  fireEvent.click(apply);
  expect(submitText).toHaveBeenCalledExactlyOnceWith(
    "/opsx-apply add greeting",
  );
});

it("copies a link that resolves back to the change", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.assign(navigator, { clipboard: { writeText } });
  setup(standard, "add greeting");
  fireEvent.click(
    await screen.findByRole("button", { name: "Copy change link" }),
  );
  expect(writeText).toHaveBeenCalled();
  const copied = String(writeText.mock.calls[0][0]);
  const hash = copied.slice(copied.indexOf("#"));
  expect(resolveRoute(hash)).toEqual({
    name: "session",
    sessionId: "s1",
    panelTab: "openspec",
    changeName: "add greeting",
  });
});

it("loads an archived change", async () => {
  setup();
  fireEvent.click(await screen.findByRole("button", { name: /old change/ }));
  expect(
    await screen.findByRole("heading", { name: "old change" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: /Tasks/ }));
  expect(await screen.findByText("Done")).toBeInTheDocument();
});

it("refreshes the open artifact and reads archives without chat actions", async () => {
  let revised = false;
  setup(
    (url) => {
      if (revised && url.pathname === `${changePath}/artifacts/proposal`)
        return json({ path: "proposal.md", text: "# Revised proposal" });
      return standard(url);
    },
    "add greeting",
    true,
  );
  expect(
    await screen.findByRole("heading", { name: "Proposal" }),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("heading", { name: "Actions" }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Apply" }),
  ).not.toBeInTheDocument();
  revised = true;
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(
    await screen.findByRole("heading", { name: "Revised proposal" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /old change/ }));
  expect(
    await screen.findByRole("heading", { name: "Archived proposal" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("link", { name: /add greeting/ }));
  expect(
    await screen.findByRole("heading", { name: "Revised proposal" }),
  ).toBeInTheDocument();
});

it.each([
  false,
  true,
])("displays the declared day (project=%s)", async (inProject) => {
  setup(standard, "add greeting", inProject);
  expect(await screen.findByText("Created 2026-12-09")).toBeInTheDocument();
});

it("normalizes dates at the shared response boundary", async () => {
  const { cache } = setup(
    (url) => {
      if (url.pathname === changePath)
        return json({ ...detail, created: "2026-02-30" });
      if (url.pathname === `${base}/archive`)
        return json({
          changes: [{ ...archive.changes[0], created: "2026-12-09T00:00:00Z" }],
        });
      return standard(url);
    },
    "add greeting",
    true,
  );
  await screen.findByRole("heading", { name: "add greeting" });
  await screen.findByRole("button", { name: /old change/ });
  expect(screen.queryByText(/^Created /)).not.toBeInTheDocument();
  const keys = [connection.baseUrl, workspaceId, projectId] as const;
  expect(cache.getQueryData(openspecStateKey(...keys))).toMatchObject({
    changes: [{ created: null }],
  });
  expect(cache.getQueryData(openspecArchiveKey(...keys))).toMatchObject({
    changes: [{ created: null }],
  });
});

it("renders icon-only commands and navigation buttons with accessible names", async () => {
  const { submitText } = setup();
  const apply = await screen.findByRole("button", { name: "Apply" });
  expect(apply).toHaveAttribute("title", "Apply: /opsx-apply");
  expect(apply).toHaveTextContent("");
  expect(apply.querySelector(".material-symbol")).toBeInTheDocument();
  expect(apply).toHaveClass("icon-btn");

  const archiveButton = screen.getByRole("button", { name: "Archive" });
  expect(archiveButton).toBeDisabled();
  expect(archiveButton).toHaveTextContent("");
  expect(archiveButton).toHaveAttribute(
    "title",
    "Unavailable: No command template named opsx-archive.",
  );
  const reason = screen.getByText(/No command template named opsx-archive/);
  expect(archiveButton).toHaveAttribute("aria-describedby", reason.id);
  expect(archiveButton.querySelector(".material-symbol")).toBeInTheDocument();
  fireEvent.click(archiveButton);
  expect(submitText).not.toHaveBeenCalled();

  const row = screen.getByRole("button", { name: /add greeting/ });
  expect(row).toHaveTextContent("add greeting");
  expect(
    screen.queryByRole("link", { name: /add greeting/ }),
  ).not.toBeInTheDocument();
  const archiveRow = screen.getByRole("button", { name: /old change/ });
  expect(archiveRow).toHaveAttribute("title", "old change");
});

it("navigates detail, archive, copy and refresh with icon buttons without turns", async () => {
  window.history.replaceState(
    null,
    "",
    "#/sessions/s1/panel/openspec/changes/add%20greeting",
  );
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  const { submitText, fetch } = setup(standard, "add greeting");
  const back = await screen.findByRole("button", { name: "All changes" });
  const refresh = screen.getByRole("button", { name: "Refresh" });
  const copy = screen.getByRole("button", { name: "Copy change link" });
  for (const button of [back, refresh, copy]) {
    expect(button).toHaveTextContent("");
    expect(button).toHaveClass("icon-btn");
    expect(button.querySelector(".material-symbol")).toBeInTheDocument();
  }
  fireEvent.click(copy);
  await waitFor(() => expect(writeText).toHaveBeenCalled());
  const proposalCalls = fetch.mock.calls.filter(
    ([request]) =>
      new URL(request.url).pathname === `${changePath}/artifacts/proposal`,
  ).length;
  fireEvent.click(refresh);
  await waitFor(() =>
    expect(
      fetch.mock.calls.filter(
        ([request]) =>
          new URL(request.url).pathname === `${changePath}/artifacts/proposal`,
      ).length,
    ).toBeGreaterThan(proposalCalls),
  );
  expect(submitText).not.toHaveBeenCalled();
  fireEvent.click(back);
  expect(window.location.hash).toBe("#/sessions/s1/panel/openspec");
  expect(submitText).not.toHaveBeenCalled();
  cleanup();

  setup();
  fireEvent.click(await screen.findByRole("button", { name: /old change/ }));
  expect(
    await screen.findByRole("heading", { name: "old change" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: /Tasks/ })).toHaveTextContent("Tasks");
  fireEvent.click(screen.getByRole("button", { name: "All changes" }));
  expect(
    await screen.findByRole("button", { name: /add greeting/ }),
  ).toBeInTheDocument();
  expect(submitText).not.toHaveBeenCalled();
});
