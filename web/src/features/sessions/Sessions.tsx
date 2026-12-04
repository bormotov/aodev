import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import { routeHref } from "../../app/routes";
import { ConfirmDialog, Menu } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState, StatusDot } from "../../components/ui";
import { text as ui } from "../../strings";
import {
  supportsChangePlanReview,
  useChangePlanApi,
  usePendingChangePlans,
} from "../changePlans/queries";
import type { ConnectionInfo } from "../connection/Connection";
import { projectWorkspaceId, useProjects } from "../projects/useProjects";
import {
  filterSessions,
  groupSessions,
  type SessionGroupKey,
} from "./groupSessions";
import {
  formatCompactMessageCount,
  formatLastActivity,
  formatMessageCount,
} from "./sessionFormat";

const groupLabel: Record<SessionGroupKey, string> = {
  today: ui.groupToday,
  yesterday: ui.groupYesterday,
  previous7: ui.groupPrevious7,
  older: ui.groupOlder,
};

function sessionAccessibleName(
  item: {
    title: string;
    message_count: number;
    updated_at: string;
    waiting_for_user?: boolean;
  },
  hasPendingPlan: boolean,
): string {
  const parts = [
    item.title || ui.untitled,
    formatMessageCount(item.message_count),
  ];
  const activity = item.waiting_for_user
    ? ui.waitingForUserLabel
    : formatLastActivity(item.updated_at);
  if (activity) parts.push(activity);
  if (hasPendingPlan) parts.push(ui.pendingChangePlan);
  return parts.join(", ");
}

function sessionAgentLabel(item: {
  agent_id?: string;
  participants: { kind: string; id: string; label?: string }[];
}): string | undefined {
  if (!item.agent_id) return undefined;
  return item.participants.find(
    (participant) =>
      participant.kind === "agent" && participant.id === item.agent_id,
  )?.label;
}

export function Sessions({
  connection,
  selected,
  onSelect,
  onUnauthorized,
  agentsAvailable = true,
  closeNavigation = () => {},
}: {
  connection: ConnectionInfo;
  selected: string;
  onSelect: (id: string) => void;
  onUnauthorized: () => void;
  agentsAvailable?: boolean;
  closeNavigation?: () => void;
}) {
  const api = createApi(connection.baseUrl, connection.token, onUnauthorized);
  const client = useQueryClient();
  const planApi = useChangePlanApi(connection, onUnauthorized);
  const pendingPlans = usePendingChangePlans(planApi, connection, true);
  const pendingSessionIds = new Set(
    supportsChangePlanReview(connection)
      ? pendingPlans.data?.map((plan) => plan.session_id)
      : undefined,
  );
  const [filter, setFilter] = useState("");
  const [projectSelection, setProjectSelection] = useState<{
    workspaceId: string | null;
    id: string;
  } | null>(null);
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [deletingId, setDeletingId] = useState("");
  const workspaceId = projectWorkspaceId(connection);
  const projectId =
    projectSelection?.workspaceId === workspaceId ? projectSelection.id : "";
  const previousWorkspaceId = useRef(workspaceId);
  const projectChoices = useProjects(api, connection);
  useEffect(() => {
    if (previousWorkspaceId.current !== workspaceId) {
      previousWorkspaceId.current = workspaceId;
      setProjectSelection(null);
    }
  }, [workspaceId]);
  const sessions = useInfiniteQuery({
    queryKey: ["sessions", connection.baseUrl, workspaceId, projectId || null],
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/sessions", {
        params: {
          query: {
            ...(pageParam ? { cursor: pageParam } : {}),
            ...(projectId && workspaceId ? { project_id: projectId } : {}),
          },
        },
      });
      if (!result.data) throw new ApiError(result.response.status);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  useEffect(() => {
    if (
      projectId &&
      sessions.error instanceof ApiError &&
      sessions.error.problem?.code === "project_not_found"
    ) {
      setProjectSelection(null);
      void projectChoices.query.refetch();
    }
  }, [projectId, sessions.error, projectChoices.query]);
  async function rename(id: string, oldTitle: string) {
    setError("");
    setProblem(undefined);
    const title = window.prompt(ui.sessionTitle, oldTitle);
    if (title === null) return;
    try {
      const result = await api.PATCH("/sessions/{session_id}", {
        params: { path: { session_id: id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { title },
      });
      if (!result.response.ok)
        result.error ? setProblem(result.error) : setError(ui.renameError);
      else client.invalidateQueries({ queryKey: ["sessions"] });
    } catch {
      setError(ui.renameError);
    }
  }
  async function remove(id: string) {
    setError("");
    setProblem(undefined);
    try {
      const result = await api.DELETE("/sessions/{session_id}", {
        params: { path: { session_id: id } },
      });
      if (!result.response.ok)
        result.response.status === 409
          ? setError(ui.busyDelete)
          : result.error
            ? setProblem(result.error)
            : setError(ui.deleteError);
      else {
        if (selected === id) onSelect("");
        client.invalidateQueries({ queryKey: ["sessions"] });
      }
    } catch {
      setError(ui.deleteError);
    }
  }
  function requestDelete(id: string) {
    setDeletingId(id);
    setConfirmOpen(true);
  }
  const loaded = sessions.data?.pages.flatMap((page) => page.items) ?? [];
  const filtered = filterSessions(loaded, filter);
  const groups = groupSessions(filtered, new Date());
  const filtering = filter.trim() !== "";
  return (
    <div className="session-nav">
      {agentsAvailable && (
        <a
          className="new-chat-link"
          href={routeHref({ name: "new" })}
          onClick={closeNavigation}
        >
          {ui.newChat}
        </a>
      )}
      <h2>{ui.sessions}</h2>
      <label className="filter">
        {ui.filterSessions}
        <input
          type="search"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
      </label>
      {filtering && <p className="hint">{ui.filterLimited}</p>}
      {workspaceId && (
        <>
          <label className="filter">
            {ui.filterProjects}
            <select
              value={projectId}
              onChange={(event) =>
                setProjectSelection(
                  event.target.value
                    ? { workspaceId, id: event.target.value }
                    : null,
                )
              }
              disabled={
                projectChoices.query.isPending || projectChoices.query.isError
              }
            >
              <option value="">{ui.allProjects}</option>
              {projectChoices.projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
          {projectChoices.query.isError && (
            <p role="alert">
              <StatusDot status="error" label={ui.projectsLoadErrorStatus} />
              {ui.projectsLoadError}{" "}
              <Button
                size="sm"
                onClick={() => void projectChoices.query.refetch()}
              >
                {ui.retry}
              </Button>
            </p>
          )}
          {projectChoices.query.hasNextPage && (
            <Button
              size="sm"
              onClick={() => void projectChoices.query.fetchNextPage()}
              disabled={projectChoices.query.isFetchingNextPage}
            >
              {ui.loadMoreProjects}
            </Button>
          )}
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      {sessions.isPending && <p>{ui.loadingSessions}</p>}
      {sessions.isError && (
        <p role="alert">
          <StatusDot status="error" label={ui.loadSessionsErrorStatus} />
          {ui.loadSessionsError}{" "}
          <Button size="sm" onClick={() => sessions.refetch()}>
            {ui.retry}
          </Button>
        </p>
      )}
      {supportsChangePlanReview(connection) && pendingPlans.isError && (
        <p role="alert">
          <StatusDot status="error" label={ui.pendingChangePlansErrorStatus} />
          {ui.loadPendingChangePlansError}{" "}
          <Button size="sm" onClick={() => void pendingPlans.refetch()}>
            {ui.retry}
          </Button>
        </p>
      )}
      {!sessions.isPending && !sessions.isError && loaded.length === 0 && (
        <EmptyState title={ui.noSessions} headingLevel={3} />
      )}
      {!sessions.isPending &&
        !sessions.isError &&
        loaded.length > 0 &&
        filtered.length === 0 && (
          <EmptyState title={ui.noFilterMatches} headingLevel={3} />
        )}
      <div className="session-groups">
        {groups.map((group) => (
          <section key={group.key} aria-labelledby={`group-${group.key}`}>
            <h3 id={`group-${group.key}`}>{groupLabel[group.key]}</h3>
            <ul>
              {group.items.map((item) => (
                <li key={item.id} className="session-row">
                  <a
                    href={routeHref({ name: "session", sessionId: item.id })}
                    className="session-open"
                    aria-current={selected === item.id ? "page" : undefined}
                    aria-label={sessionAccessibleName(
                      item,
                      pendingSessionIds.has(item.id),
                    )}
                    onClick={(event) => {
                      event.preventDefault();
                      onSelect(item.id);
                    }}
                  >
                    <span className="session-row-heading">
                      <span className="session-title">
                        {item.title || ui.dash}
                      </span>
                      {pendingSessionIds.has(item.id) && (
                        <span
                          className="session-plan-indicator"
                          aria-hidden="true"
                        >
                          {ui.pendingChangePlanShort}
                        </span>
                      )}
                    </span>
                    <span className="session-meta">
                      {item.waiting_for_user ? (
                        <span className="waiting-label">
                          {ui.waitingForUserLabel}
                        </span>
                      ) : (
                        formatLastActivity(item.updated_at)
                      )}
                      {sessionAgentLabel(item) && (
                        <>
                          {" · "}
                          {sessionAgentLabel(item)}
                        </>
                      )}
                      {item.message_count > 0 && (
                        <>
                          {" · "}
                          {formatCompactMessageCount(item.message_count)}
                        </>
                      )}
                      {item.active_turn_id && !item.waiting_for_user && (
                        <>
                          {" · "}
                          <span className="running" aria-hidden="true" />
                          <span className="sr-only">{ui.running}</span>
                        </>
                      )}
                    </span>
                  </a>
                  <div className="session-overflow">
                    <Menu.Root>
                      <Menu.Trigger asChild>
                        <button
                          type="button"
                          className="icon-btn"
                          aria-label={`${ui.moreActions} ${item.title || item.id}`}
                        >
                          <span aria-hidden="true">···</span>
                        </button>
                      </Menu.Trigger>
                      <Menu.Content>
                        <Menu.Item onSelect={() => rename(item.id, item.title)}>
                          {ui.rename}
                        </Menu.Item>
                        <Menu.Item onSelect={() => requestDelete(item.id)}>
                          {ui.delete}
                        </Menu.Item>
                      </Menu.Content>
                    </Menu.Root>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {sessions.hasNextPage && (
        <Button
          onClick={() => sessions.fetchNextPage()}
          disabled={sessions.isFetchingNextPage}
        >
          {ui.loadMore}
        </Button>
      )}
      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={ui.deleteConfirm}
        description={ui.deleteConversation}
        cancelLabel={ui.cancel}
        confirmLabel={ui.delete}
        onConfirm={() => {
          if (deletingId) {
            remove(deletingId);
            setDeletingId("");
          }
        }}
      />
    </div>
  );
}
