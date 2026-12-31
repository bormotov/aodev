// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import type { ConnectionInfo } from "../connection/Connection";
import { availablePanelTabs, type PanelTabContext } from "./tabs";

vi.mock("./BoardTab", () => ({ BoardTab: () => <div>board</div> }));
vi.mock("../openspec/OpenSpecTab", () => ({
  OpenSpecTab: () => <div>openspec</div>,
}));

const connection: ConnectionInfo = {
  baseUrl: "https://example.test/v1",
  token: "",
  implementation: "test",
  version: "1.0",
  capabilities: [
    "sessions",
    "projects",
    "project-kanban-board",
    "session-panel",
    "openspec",
  ],
  active_workspace_id: "workspace-a",
};

const project: components["schemas"]["Project"] = {
  id: "project-a",
  workspace_id: "workspace-a",
  name: "Research",
  directory: "research",
  board_enabled: true,
  openspec_enabled: true,
};

const session = {
  id: "session-a",
  agent_id: "agent-a",
  project_id: "project-a",
  title: "",
  created_at: "2026-12-09T00:00:00Z",
  updated_at: "2026-12-09T00:00:00Z",
  messages: [],
  panel: { open: false, tab: null },
} as unknown as components["schemas"]["Session"];

function context(overrides: Partial<PanelTabContext> = {}): PanelTabContext {
  return {
    connection,
    session,
    project,
    changeName: undefined,
    cardHref: (id) => `#/cards/${id}`,
    boardHref: "#/board",
    changeHref: (name) => `#/changes/${name}`,
    selectionHref: (selection) =>
      selection
        ? `#/changes/${encodeURIComponent(selection.changeName)}`
        : "#/openspec",
    openspecHref: "#/openspec",
    submitText: vi.fn(),
    onUnauthorized: vi.fn(),
    ...overrides,
  };
}

function ids(ctx: PanelTabContext): string[] {
  return availablePanelTabs(ctx).map((tab) => tab.id);
}

afterEach(cleanup);

it("offers OpenSpec for an enabled project with a directory", () => {
  expect(ids(context())).toEqual(["board", "openspec"]);
});

it("hides OpenSpec for a projectless session", () => {
  expect(ids(context({ session: { ...session, project_id: null } }))).toEqual(
    [],
  );
});

it("hides OpenSpec for a directoryless project", () => {
  expect(ids(context({ project: { ...project, directory: null } }))).toEqual([
    "board",
  ]);
});

it("hides OpenSpec when the project has not enabled it", () => {
  expect(
    ids(context({ project: { ...project, openspec_enabled: false } })),
  ).toEqual(["board"]);
});

it("hides OpenSpec when the server or panel lacks support", () => {
  expect(
    ids(
      context({
        connection: { ...connection, capabilities: ["sessions", "projects"] },
      }),
    ),
  ).toEqual([]);
  expect(
    ids(
      context({
        connection: {
          ...connection,
          capabilities: connection.capabilities.filter(
            (capability) => capability !== "openspec",
          ),
        },
      }),
    ),
  ).toEqual(["board"]);
});

it("renders the OpenSpec tab with its context", () => {
  const tabs = availablePanelTabs(context({ changeName: "add greeting" })) as {
    id: string;
    content: ReactNode;
  }[];
  expect(tabs.find((tab) => tab.id === "openspec")?.content).toBeTruthy();
});
