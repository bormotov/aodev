import {
  type InfiniteData,
  useInfiniteQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRef } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { operations } from "../../api/schema";
import { routeHref } from "../../app/routes";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState } from "../../components/ui";
import { orderByName } from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import {
  formatLastActivity,
  formatMessageCount,
} from "../sessions/sessionFormat";
import { useSessionRowActions } from "../sessions/useSessionRowActions";
import { SessionTasksCell } from "./TaskLinks";
import type { Project } from "./useProjects";

type SessionPage =
  operations["listSessions"]["responses"][200]["content"]["application/json"];

export function ProjectSessions({
  api,
  connection,
  project,
}: {
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  project: Project;
}) {
  const cache = useQueryClient();
  const sectionTitle = useRef<HTMLHeadingElement>(null);
  const queryKey = [
    "sessions",
    connection.baseUrl,
    project.workspace_id,
    { projectId: project.id },
  ] as const;
  const sessions = useInfiniteQuery({
    queryKey,
    initialPageParam: "",
    queryFn: async ({ pageParam, signal }) => {
      const result = await api.GET("/sessions", {
        params: {
          query: {
            project_id: project.id,
            ...(pageParam ? { cursor: pageParam } : {}),
          },
        },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  const removeRow = (id: string) => {
    cache.setQueryData<InfiniteData<SessionPage>>(
      queryKey,
      (current) =>
        current && {
          ...current,
          pages: current.pages.map((page) => ({
            ...page,
            items: page.items.filter((session) => session.id !== id),
          })),
        },
    );
    window.setTimeout(() => {
      if (document.activeElement === document.body)
        sectionTitle.current?.focus();
    }, 0);
  };
  const { menu, notice, dialog } = useSessionRowActions(api, connection, {
    onDeleted: removeRow,
    onMoved: (id, destination) => {
      if (destination !== project.id) removeRow(id);
    },
  });
  const denied =
    sessions.error instanceof ApiError &&
    [401, 403, 404].includes(sessions.error.status);
  const byId = new Map<string, SessionPage["items"][number]>();
  if (!denied) {
    for (const page of sessions.data?.pages ?? []) {
      for (const item of page.items) {
        if (item.project_id === project.id && !byId.has(item.id))
          byId.set(item.id, item);
      }
    }
  }
  const taskLinksEnabled =
    connection.capabilities.includes("task-session-links");
  const retry = () =>
    sessions.isFetchNextPageError
      ? sessions.fetchNextPage()
      : sessions.refetch();
  return (
    <section
      className="project-sessions"
      aria-labelledby="project-sessions-title"
    >
      <div className="board-panel-heading">
        <h2 id="project-sessions-title" tabIndex={-1} ref={sectionTitle}>
          {ui.sessions}
        </h2>
        {connection.capabilities.includes("agents") && (
          <a
            className="new-chat-link"
            href={routeHref({ name: "new", projectId: project.id })}
          >
            {ui.newChat}
          </a>
        )}
      </div>
      {notice}
      {sessions.isPending ? <output>{ui.loadingSessions}</output> : null}
      {sessions.isError && (
        <ProblemNotice
          message={denied ? ui.projectNotFound : ui.loadSessionsError}
          onRetry={() => void retry()}
        />
      )}
      {byId.size > 0 && (
        <div className="project-sessions-table-scroll">
          <table
            className="project-sessions-table"
            aria-labelledby="project-sessions-title"
          >
            <thead>
              <tr>
                <th scope="col">{ui.sessionTitle}</th>
                <th scope="col">{ui.agents}</th>
                <th scope="col">{ui.projectSessionMessages}</th>
                <th scope="col">{ui.projectSessionActivity}</th>
                {taskLinksEnabled && <th scope="col">{ui.linkedTasks}</th>}
                <th scope="col">
                  <span className="sr-only">{ui.moreActions}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {Array.from(byId.values(), (item) => {
                const agents = orderByName(
                  (item.session_participants ?? [])
                    .filter((member) => member.kind === "agent")
                    .map((member) => ({
                      member,
                      name:
                        member.display_name ||
                        item.participants?.find(
                          (participant) =>
                            participant.kind === "agent" &&
                            participant.id === member.agent_id,
                        )?.label ||
                        member.agent_id ||
                        ui.dash,
                    })),
                  (agent) => agent.member.agent_id || agent.member.id,
                  (agent) => agent.name,
                );
                return (
                  <tr key={item.id}>
                    <td>
                      <a
                        href={routeHref({
                          name: "session",
                          sessionId: item.id,
                        })}
                        aria-label={item.title || ui.untitled}
                      >
                        {item.active_turn_id && !item.waiting_for_user && (
                          <span className="running" aria-hidden="true" />
                        )}
                        {item.title || ui.dash}
                      </a>
                      {item.waiting_for_user ? (
                        <span className="waiting-label">
                          {ui.waitingForUserLabel}
                        </span>
                      ) : item.active_turn_id ? (
                        <span className="sr-only">{ui.running}</span>
                      ) : null}
                    </td>
                    <td>
                      {agents.length ? (
                        <span className="project-session-agents">
                          {agents.map(({ member, name }, index) => (
                            <span key={member.id}>
                              {index > 0 ? ", " : ""}
                              {member.agent_id ? (
                                <a
                                  href={routeHref({
                                    name: "agent",
                                    agentId: member.agent_id,
                                  })}
                                >
                                  {name}
                                </a>
                              ) : (
                                name
                              )}
                            </span>
                          ))}
                        </span>
                      ) : (
                        ui.dash
                      )}
                    </td>
                    <td>{formatMessageCount(item.message_count)}</td>
                    <td>
                      <time
                        dateTime={item.updated_at}
                        title={new Date(item.updated_at).toLocaleString()}
                      >
                        {formatLastActivity(item.updated_at)}
                      </time>
                    </td>
                    {taskLinksEnabled && (
                      <td className="project-session-tasks">
                        <SessionTasksCell
                          api={api}
                          connection={connection}
                          session={item}
                          workspaceId={project.workspace_id}
                        />
                      </td>
                    )}
                    <td>{menu(item)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {!sessions.isPending && !sessions.isError && byId.size === 0 && (
        <EmptyState title={ui.noSessions} />
      )}
      {!denied && sessions.hasNextPage && !sessions.isFetchNextPageError && (
        <Button
          onClick={() => void sessions.fetchNextPage()}
          disabled={sessions.isFetchingNextPage}
        >
          {sessions.isFetchingNextPage ? ui.loadingSessions : ui.loadMore}
        </Button>
      )}
      {dialog}
    </section>
  );
}
