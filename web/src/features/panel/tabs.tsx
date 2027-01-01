import type { ReactNode } from "react";
import type { components } from "../../api/schema";
import {
  type OpenSpecArtifact,
  type OpenSpecSelection,
  routeHref,
} from "../../app/routes";
import type { ConnectionInfo } from "../connection/Connection";
import { OpenSpecTab } from "../openspec/OpenSpecTab";
import type { TaskChatTurn } from "../projects/useProjectBoard";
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
  changeName?: string;
  archived?: boolean;
  artifact?: OpenSpecArtifact;
  capability?: string;
  section?: string;
  changeHref: (name: string) => string;
  selectionHref: (selection: OpenSpecSelection | null) => string;
  openspecHref: string;
  submitText: (text: string) => void;
  onTakeIntoChat?: (turn: TaskChatTurn, text: string) => void;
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
        session={context.session}
        onUnauthorized={context.onUnauthorized}
        workspaceId={project.workspace_id}
        projectId={project.id}
        projectName={project.name}
        cardId={context.cardId}
        cardHref={context.cardHref}
        boardHref={context.boardHref}
        sessionHref={(id) => routeHref({ name: "session", sessionId: id })}
        onTakeIntoChat={context.onTakeIntoChat}
      />
    );
  },
};

const openspecTab: PanelTabDefinition = {
  id: "openspec",
  label: "OpenSpec",
  requires: ({ connection, session, project }) =>
    connection.capabilities.includes("session-panel") &&
    connection.capabilities.includes("openspec") &&
    session.project_id !== null &&
    project !== null &&
    project.openspec_enabled === true &&
    project.directory !== null,
  render: (context) => {
    const project = context.project;
    if (!project) return null;
    return (
      <OpenSpecTab
        connection={context.connection}
        onUnauthorized={context.onUnauthorized}
        workspaceId={project.workspace_id}
        projectId={project.id}
        projectName={project.name}
        changeName={context.changeName}
        archived={context.archived}
        artifact={context.artifact}
        capability={context.capability}
        section={context.section}
        changeHref={context.changeHref}
        selectionHref={context.selectionHref}
        openspecHref={context.openspecHref}
        cardHref={context.cardHref}
        submitText={context.submitText}
      />
    );
  },
};

/** Every panel data source declares its requirements before it appears. */
export const PANEL_TABS: readonly PanelTabDefinition[] = [
  boardTab,
  openspecTab,
];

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
