import { useState } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { routeHref } from "../../app/routes";
import {
  MaterialSymbol,
  type MaterialSymbolName,
} from "../../components/MaterialSymbol";
import { Menu } from "../../components/overlays";
import { IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import { boardTypeSymbols } from "./boardPresentation";
import { useAllSessionTasks } from "./useProjectBoard";

type TaskSummary = components["schemas"]["LinkedTaskSummary"];
type TaskLike = Pick<
  TaskSummary,
  | "card_id"
  | "project_id"
  | "available"
  | "latest_at"
  | "origins"
  | "title"
  | "task_type"
  | "column_label"
>;

export function linkedOriginLabel(
  origin: components["schemas"]["TaskSessionEvent"]["origin"],
): string {
  switch (origin) {
    case "run":
      return ui.linkedOriginRun;
    case "creation":
      return ui.linkedOriginCreation;
    case "take":
      return ui.linkedOriginTake;
    case "take_into_chat":
      return ui.linkedOriginTakeIntoChat;
  }
}

export function linkedOriginLabels(
  origins: readonly components["schemas"]["TaskSessionEvent"]["origin"][],
): string[] {
  return [...new Set(origins)].map(linkedOriginLabel);
}

export function linkedTaskSymbol(
  task: Pick<TaskLike, "task_type">,
): MaterialSymbolName {
  const type = task.task_type;
  return type && Object.hasOwn(boardTypeSymbols, type)
    ? boardTypeSymbols[type]
    : "task_alt";
}

export function linkedTaskHint(task: TaskLike): string {
  return [
    task.available ? task.title || ui.untitled : ui.linkedTaskUnavailable,
    task.available ? task.column_label : undefined,
    ...linkedOriginLabels(task.origins),
  ]
    .filter(Boolean)
    .join(" · ");
}

export function fullBoardTaskHref(
  task: Pick<TaskLike, "project_id" | "card_id">,
): string {
  return routeHref({
    name: "project-workspace",
    projectId: task.project_id,
    tab: "board",
    cardId: task.card_id,
  });
}

export function panelTaskHref(
  sessionId: string,
  task: Pick<TaskLike, "project_id" | "card_id">,
): string {
  return routeHref({
    name: "session",
    sessionId,
    panelTab: "board",
    cardId: task.card_id,
    cardProjectId: task.project_id,
  });
}

function TaskIcon({ task, href }: { task: TaskLike; href: string }) {
  const label = linkedTaskHint(task);
  if (!task.available) {
    return (
      <IconButton
        className="linked-task-link"
        label={label}
        variant="secondary"
        disabled
      >
        <MaterialSymbol name={linkedTaskSymbol(task)} />
      </IconButton>
    );
  }
  return (
    <a
      className="icon-btn linked-task-link"
      href={href}
      title={label}
      aria-label={label}
    >
      <MaterialSymbol name={linkedTaskSymbol(task)} />
    </a>
  );
}

function TaskOverflowMenu({
  api,
  baseUrl,
  workspaceId,
  sessionId,
  previews,
  overflow,
  href,
}: {
  api: ReturnType<typeof createApi>;
  baseUrl: string;
  workspaceId: string | null;
  sessionId: string;
  previews: readonly TaskLike[];
  overflow: number;
  href: (task: TaskLike) => string;
}) {
  const [opened, setOpened] = useState(false);
  const query = useAllSessionTasks(
    api,
    baseUrl,
    workspaceId,
    sessionId,
    opened,
  );
  const tasks: readonly TaskLike[] = query.data ?? previews;
  return (
    <Menu.Root onOpenChange={setOpened}>
      <Menu.Trigger asChild>
        <button
          type="button"
          className="chip linked-task-overflow"
          aria-label={ui.showAllLinkedTasks(overflow)}
          title={ui.showAllLinkedTasks(overflow)}
        >
          +{overflow}
        </button>
      </Menu.Trigger>
      <Menu.Content className="linked-task-menu">
        {query.isError ? (
          <Menu.Item disabled>{ui.linkedTasksLoadError}</Menu.Item>
        ) : query.isPending && !previews.length ? (
          <Menu.Item disabled>{ui.loadingLinkedTasks}</Menu.Item>
        ) : tasks.length === 0 ? (
          <Menu.Item disabled>{ui.noLinkedTasks}</Menu.Item>
        ) : (
          tasks.map((task) => {
            const hint = linkedTaskHint(task);
            const text = task.available
              ? [
                  task.title || ui.untitled,
                  task.column_label,
                  ...linkedOriginLabels(task.origins),
                ]
                  .filter(Boolean)
                  .join(" · ")
              : hint;
            return task.available ? (
              <Menu.Item key={`${task.project_id}:${task.card_id}`} asChild>
                <a href={href(task)} title={hint} aria-label={hint}>
                  <MaterialSymbol name={linkedTaskSymbol(task)} />
                  <span>{text}</span>
                </a>
              </Menu.Item>
            ) : (
              <Menu.Item
                key={`${task.project_id}:${task.card_id}`}
                disabled
                title={hint}
              >
                <MaterialSymbol name={linkedTaskSymbol(task)} />
                <span>{text}</span>
              </Menu.Item>
            );
          })
        )}
        {query.isPending && previews.length > 0 && (
          <Menu.Item disabled>{ui.loadingLinkedTasks}</Menu.Item>
        )}
      </Menu.Content>
    </Menu.Root>
  );
}

/**
 * Header task links for one conversation.
 *
 * Same-project tasks open in the session's board panel when it is available;
 * everything else opens the owning full board.
 */
export function LinkedTaskLinks({
  api,
  connection,
  sessionId,
  session,
  workspaceId,
  panelBoardAvailable,
}: {
  api: ReturnType<typeof createApi>;
  connection: {
    baseUrl: string;
    capabilities: readonly string[];
  };
  sessionId: string;
  session: Pick<
    components["schemas"]["Session"],
    "project_id" | "task_link_count" | "linked_tasks"
  >;
  workspaceId: string | null;
  panelBoardAvailable: boolean;
}) {
  if (!connection.capabilities.includes("task-session-links")) return null;
  const count = session.task_link_count ?? 0;
  if (count <= 0) return null;
  const previews = (session.linked_tasks ?? []).slice(0, 3);
  const overflow = Math.max(0, count - previews.length);
  const href = (task: TaskLike) =>
    task.available &&
    panelBoardAvailable &&
    session.project_id !== null &&
    task.project_id === session.project_id
      ? panelTaskHref(sessionId, task)
      : fullBoardTaskHref(task);
  return (
    <span
      className="linked-task-links"
      role="toolbar"
      aria-label={ui.linkedTasks}
    >
      {previews.map((task) => (
        <TaskIcon
          key={`${task.project_id}:${task.card_id}`}
          task={task}
          href={href(task)}
        />
      ))}
      {overflow > 0 && (
        <TaskOverflowMenu
          api={api}
          baseUrl={connection.baseUrl}
          workspaceId={workspaceId}
          sessionId={sessionId}
          previews={previews}
          overflow={overflow}
          href={href}
        />
      )}
    </span>
  );
}

/** Tasks cell in the project Sessions table. Links always open full boards. */
export function SessionTasksCell({
  api,
  connection,
  session,
  workspaceId,
}: {
  api: ReturnType<typeof createApi>;
  connection: {
    baseUrl: string;
    capabilities: readonly string[];
  };
  session: Pick<
    components["schemas"]["Session"],
    "id" | "task_link_count" | "linked_tasks"
  >;
  workspaceId: string;
}) {
  const count = session.task_link_count ?? 0;
  if (count <= 0) return null;
  const previews = (session.linked_tasks ?? []).slice(0, 3);
  const overflow = Math.max(0, count - previews.length);
  if (count === 1) {
    const task = previews[0];
    if (!task) return null;
    const hint = linkedTaskHint(task);
    if (!task.available) {
      return (
        <span
          className="linked-task-single linked-task-unavailable"
          title={hint}
          role="img"
          aria-label={hint}
        >
          <MaterialSymbol name={linkedTaskSymbol(task)} />
          <span>{ui.linkedTaskUnavailable}</span>
        </span>
      );
    }
    const typeLabel = ui.boardTaskType(task.task_type ?? "task");
    return (
      <a
        className="linked-task-single"
        href={fullBoardTaskHref(task)}
        title={hint}
        aria-label={`${typeLabel} · ${hint}`}
      >
        <span className="linked-task-single-icon" title={typeLabel}>
          <MaterialSymbol name={linkedTaskSymbol(task)} />
        </span>
        <span>{task.title || ui.untitled}</span>
      </a>
    );
  }
  return (
    <span
      className="linked-task-links"
      role="toolbar"
      aria-label={ui.linkedTasks}
    >
      {previews.map((task) => (
        <TaskIcon
          key={`${task.project_id}:${task.card_id}`}
          task={task}
          href={fullBoardTaskHref(task)}
        />
      ))}
      {overflow > 0 && (
        <TaskOverflowMenu
          api={api}
          baseUrl={connection.baseUrl}
          workspaceId={workspaceId}
          sessionId={session.id}
          previews={previews}
          overflow={overflow}
          href={fullBoardTaskHref}
        />
      )}
    </span>
  );
}
