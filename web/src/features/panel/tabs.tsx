import type { ReactNode } from "react";
import type { components } from "../../api/schema";
import type { ConnectionInfo } from "../connection/Connection";
import { supportsProjectBoard } from "../projects/useProjects";
import { BoardTab } from "./BoardTab";

type Project = components["schemas"]["Project"];

export interface PanelTabContext {
  connection: ConnectionInfo;
  session: components["schemas"]["Session"];
  project: Project | null;
  cardId?: string;
  cardHref: (cardId: string) => string;
  boardHref: string;
  onUnauthorized: () => void;
}

export interface PanelTabDefinition {
  id: string;
  label: string;
  requires: (context: PanelTabContext) => boolean;
  render: (context: PanelTabContext) => ReactNode;
}

export interface PanelTab {
  id: string;
  label: string;
  content: ReactNode;
}

const boardTab: PanelTabDefinition = {
  id: "board",
  label: "Board",
  requires: ({ connection, session, project }) =>
    connection.capabilities.includes("session-panel") &&
    supportsProjectBoard(connection) &&
    session.project_id !== null &&
    project !== null &&
    project.board_enabled === true,
  render: (context) => {
    const project = context.project;
    if (!project) return null;
    return (
      <BoardTab
        connection={context.connection}
        onUnauthorized={context.onUnauthorized}
        workspaceId={project.workspace_id}
        projectId={project.id}
        projectName={project.name}
        cardId={context.cardId}
        cardHref={context.cardHref}
        boardHref={context.boardHref}
      />
    );
  },
};

/** Every panel data source declares its requirements before it appears. */
export const PANEL_TABS: readonly PanelTabDefinition[] = [boardTab];

export function availablePanelTabs(context: PanelTabContext): PanelTab[] {
  return PANEL_TABS.filter((tab) => tab.requires(context)).map((tab) => ({
    id: tab.id,
    label: tab.label,
    content: tab.render(context),
  }));
}

export function panelTabAvailable(
  id: string | null | undefined,
  context: PanelTabContext,
): boolean {
  return Boolean(
    id && PANEL_TABS.some((tab) => tab.id === id && tab.requires(context)),
  );
}
