import { useEffect, useMemo } from "react";
import { ApiError, createApi } from "../../api/client";
import { Page } from "../../app/Page";
import {
  type ProjectTab,
  type ProjectWorkspaceRoute,
  replaceRoute,
  routeHref,
} from "../../app/routes";
import { ProblemNotice } from "../../components/ProblemNotice";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { ProjectOpenSpecView } from "../openspec/ProjectOpenSpecView";
import { ProjectBoardView } from "./ProjectBoardView";
import { ProjectSessions } from "./ProjectSessions";
import { ProjectSettingsMenu } from "./ProjectSettingsMenu";
import {
  projectWorkspaceId,
  supportsOpenSpec,
  supportsProjectBoard,
  useProject,
} from "./useProjects";

const tabLabels: Record<ProjectTab, string> = {
  board: ui.boardPanelTab,
  sessions: ui.sessions,
  openspec: ui.projectOpenSpecTab,
};

export function ProjectWorkspace({
  connection,
  route,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  route: ProjectWorkspaceRoute;
  onUnauthorized: () => void;
}) {
  const { projectId, tab } = route;
  const workspaceId = projectWorkspaceId(connection);
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const query = useProject(api, connection, projectId);
  const project =
    query.isFetchedAfterMount && !query.isError ? query.data : undefined;
  const board =
    project?.board_enabled === true && supportsProjectBoard(connection);
  const openspec =
    Boolean(project?.directory) &&
    project?.openspec_enabled === true &&
    supportsOpenSpec(connection);
  const preferenceKey = `aodev.project-tab:${JSON.stringify([connection.baseUrl, workspaceId, projectId])}`;
  const tabs: ProjectTab[] = [
    ...(board ? ["board" as const] : []),
    "sessions",
    ...(openspec ? ["openspec" as const] : []),
  ];
  const tabAvailable = tab !== undefined && tabs.includes(tab);

  useEffect(() => {
    if (!project || !workspaceId) return;
    if (tab) {
      if (tabAvailable) {
        try {
          window.localStorage.setItem(preferenceKey, tab);
        } catch {
          // Navigation still works without persistent storage.
        }
      }
      return;
    }
    let saved: string | null = null;
    try {
      saved = window.localStorage.getItem(preferenceKey);
    } catch {
      // Use the default if storage is unavailable.
    }
    const destination =
      saved === "sessions" ||
      (saved === "openspec" && openspec) ||
      (saved === "board" && board)
        ? saved
        : board
          ? "board"
          : "sessions";
    replaceRoute({ name: "project-workspace", projectId, tab: destination });
  }, [
    board,
    openspec,
    preferenceKey,
    project,
    projectId,
    tab,
    tabAvailable,
    workspaceId,
  ]);

  const destination = { name: "project-workspace", projectId } as const;
  if (!workspaceId || !project) {
    const unavailable =
      query.error instanceof ApiError &&
      [403, 404].includes(query.error.status);
    return (
      <Page title={ui.projects}>
        {!workspaceId ? (
          <ProblemNotice message={ui.projectsUnavailable} />
        ) : unavailable ? (
          <ProblemNotice message={ui.projectNotFound} />
        ) : query.isError ? (
          <ProblemNotice
            message={ui.projectsLoadError}
            onRetry={() => void query.refetch()}
          />
        ) : (
          <output>{ui.loadingProjects}</output>
        )}
        {(!workspaceId || unavailable) && (
          <p>
            <a href={routeHref({ name: "projects" })}>{ui.projects}</a>
          </p>
        )}
      </Page>
    );
  }

  return (
    <Page
      title={project.name}
      focusKey={routeHref(route)}
      className="project-workspace"
      actions={<ProjectSettingsMenu project={project} />}
      navigation={
        <nav className="project-workspace-tabs" aria-label={ui.projectTabs}>
          {tabs.map((name) => (
            <a
              key={name}
              href={routeHref({ ...destination, tab: name })}
              aria-current={tab === name ? "page" : undefined}
            >
              {tabLabels[name]}
            </a>
          ))}
        </nav>
      }
    >
      {tab && !tabAvailable ? (
        <>
          <ProblemNotice
            message={
              tab === "board"
                ? ui.projectBoardUnavailable
                : ui.openspecUnavailable
            }
          />
          <p>
            <a href={routeHref({ ...destination, tab: "sessions" })}>
              {ui.sessions}
            </a>
          </p>
        </>
      ) : route.tab === "board" ? (
        <ProjectBoardView
          api={api}
          connection={connection}
          project={project}
          cardId={route.cardId}
          onUnauthorized={onUnauthorized}
        />
      ) : route.tab === "sessions" ? (
        <ProjectSessions api={api} connection={connection} project={project} />
      ) : route.tab === "openspec" ? (
        <ProjectOpenSpecView
          connection={connection}
          workspaceId={workspaceId}
          projectId={projectId}
          changeName={route.changeName}
          archived={route.archived}
          artifact={route.artifact}
          capability={route.capability}
          section={route.section}
          changeHref={(changeName) =>
            routeHref({ ...destination, tab: "openspec", changeName })
          }
          cardHref={(cardId) =>
            routeHref({ ...destination, tab: "board", cardId })
          }
          selectionHref={(selection) =>
            routeHref({
              ...destination,
              tab: "openspec",
              ...(selection ?? {}),
            })
          }
          openspecHref={routeHref({ ...destination, tab: "openspec" })}
          onUnauthorized={onUnauthorized}
        />
      ) : null}
    </Page>
  );
}
