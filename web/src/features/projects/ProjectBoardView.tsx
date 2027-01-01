import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type createApi, createRootApi } from "../../api/client";
import { type OpenSpecSelection, routeHref } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { useBoardFinishDialog } from "./BoardFinishDialog";
import { CreateCardForm, RenameColumnForm } from "./BoardForms";
import { useBoardRunDialog } from "./BoardRunDialog";
import {
  ExpandedBoardLinkedSessions,
  ExpandedBoardRuns,
} from "./BoardSessionLinks";
import {
  boardCapabilities,
  boardIsBlocked,
  boardPartition,
  boardWorkflowRetiredMessage,
} from "./boardPresentation";
import { ProjectBoardCard } from "./ProjectBoardCard";
import {
  boardAccessError,
  boardKey,
  useBoardMutation,
  useProjectBoard,
} from "./useProjectBoard";
import type { Project } from "./useProjects";

export function ProjectBoardView({
  api,
  connection,
  project,
  cardId,
  onUnauthorized = () => {},
}: {
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  project: Project;
  cardId?: string;
  onUnauthorized?: () => void;
}) {
  const { baseUrl } = connection;
  const { id: projectId, workspace_id: workspaceId } = project;
  const cache = useQueryClient();
  const workflowApi = useMemo(
    () => createRootApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection.baseUrl, connection.token, onUnauthorized],
  );
  const [accessLost, setAccessLost] = useState(false);
  const target = useRef<HTMLElement>(null);
  const lastRevealed = useRef<string | undefined>(undefined);
  const [editor, setEditor] = useState<
    { kind: "create" } | { kind: "rename"; columnId: string } | null
  >(null);
  const query = useProjectBoard(
    api,
    baseUrl,
    workspaceId,
    projectId,
    !accessLost,
    true,
  );
  const options = boardCapabilities(connection.capabilities);
  const mutation = useBoardMutation(api, baseUrl, workspaceId, projectId, {
    taskResultHistory: options.taskResultHistory,
    workflowApi,
  });
  const denied =
    boardAccessError(query.error) || boardAccessError(mutation.error);
  const { openFinish, dialog: finishDialog } = useBoardFinishDialog({
    api,
    workflowApi,
    connection,
    workspaceId,
    projectId,
  });
  const { openRun, dialog } = useBoardRunDialog({
    api,
    workflowApi,
    connection,
    workspaceId,
    projectId,
  });
  const board = query.isFetchedAfterMount ? query.data : undefined;
  const cardHref = (id: string) =>
    routeHref({
      name: "project-workspace",
      projectId,
      tab: "board",
      cardId: id,
    });
  const openspecHref = (selection: OpenSpecSelection) =>
    routeHref({
      name: "project-workspace",
      projectId,
      tab: "openspec",
      ...selection,
    });
  const selected =
    !!cardId && !!board?.cards.some((card) => card.id === cardId);
  useEffect(() => {
    if (!selected || denied || accessLost) {
      lastRevealed.current = undefined;
      return;
    }
    if (lastRevealed.current === cardId || !target.current) return;
    lastRevealed.current = cardId;
    target.current.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    target.current.focus({ preventScroll: true });
  }, [accessLost, cardId, denied, selected]);
  useEffect(() => {
    if (denied) setAccessLost(true);
  }, [denied]);
  useEffect(() => {
    if (accessLost) {
      cache.removeQueries({
        queryKey: boardKey(baseUrl, workspaceId, projectId),
      });
      cache.removeQueries({
        queryKey: ["board-results", workspaceId, projectId],
      });
      cache.removeQueries({
        queryKey: ["board-result", workspaceId, projectId],
      });
    }
  }, [accessLost, cache, baseUrl, workspaceId, projectId]);
  useEffect(() => {
    if (accessLost || denied) return;
    const refreshVisible = () => {
      if (document.visibilityState === "hidden") return;
      void cache.refetchQueries(
        {
          queryKey: boardKey(baseUrl, workspaceId, projectId),
          type: "active",
          predicate: (entry) => !boardAccessError(entry.state.error),
        },
        { cancelRefetch: false },
      );
    };
    window.addEventListener("focus", refreshVisible);
    document.addEventListener("visibilitychange", refreshVisible);
    return () => {
      window.removeEventListener("focus", refreshVisible);
      document.removeEventListener("visibilitychange", refreshVisible);
    };
  }, [accessLost, baseUrl, cache, denied, projectId, workspaceId]);

  if (denied || accessLost)
    return <ProblemNotice message={ui.projectBoardUnavailable} />;
  if (!board)
    return query.isError ? (
      <ProblemNotice
        message={ui.projectBoardLoadError}
        onRetry={() => void query.refetch()}
      />
    ) : (
      <output>{ui.loadingProjectBoard}</output>
    );
  const closeEditor = () => {
    setEditor(null);
    mutation.reset();
  };
  return (
    <section className="project-board-view" aria-label={ui.projectBoard}>
      {dialog}
      {finishDialog}
      {query.isError && (
        <ProblemNotice
          message={ui.projectBoardLoadError}
          onRetry={() => void query.refetch()}
        />
      )}
      {mutation.isError &&
        (() => {
          const problem =
            mutation.error instanceof ApiError
              ? mutation.error.problem
              : undefined;
          const retired = boardWorkflowRetiredMessage(problem);
          return (
            <ProblemNotice
              message={retired ?? ui.projectBoardSaveError}
              problem={retired ? undefined : problem}
            />
          );
        })()}
      {cardId && !selected && (
        <div>
          <ProblemNotice message={ui.projectBoardCardUnavailable} />
          <a
            href={routeHref({
              name: "project-workspace",
              projectId,
              tab: "board",
            })}
          >
            {ui.projectBoard}
          </a>
        </div>
      )}
      <section
        className="project-board-scroll"
        aria-label={ui.projectBoardColumns}
        // biome-ignore lint/a11y/noNoninteractiveTabindex: The board viewport must be keyboard-scrollable.
        tabIndex={0}
      >
        <div className="project-board-columns">
          {board.columns.map((column) => {
            const cards = boardPartition(
              board.cards.filter((card) => card.column_id === column.id),
            );
            return (
              <section
                className="project-board-column"
                key={column.id}
                aria-label={column.label}
              >
                <div className="project-board-column-heading">
                  <h2>{column.label}</h2>
                  <span className="project-board-count">
                    <span aria-hidden="true">{cards.length}</span>
                    <span className="sr-only">
                      {ui.boardCardCount(cards.length)}
                    </span>
                  </span>
                  {column.role === "backlog" && editor?.kind !== "create" && (
                    <IconButton
                      label={ui.addBoardCard}
                      title={ui.addBoardCardToBacklog}
                      disabled={!!editor || mutation.isPending}
                      onClick={() => {
                        mutation.reset();
                        setEditor({ kind: "create" });
                      }}
                    >
                      <MaterialSymbol name="add" />
                    </IconButton>
                  )}
                  <IconButton
                    label={ui.renameBoardColumn(column.label)}
                    disabled={!!editor || mutation.isPending}
                    onClick={() => {
                      mutation.reset();
                      setEditor({ kind: "rename", columnId: column.id });
                    }}
                  >
                    <MaterialSymbol name="edit" />
                  </IconButton>
                </div>
                {editor?.kind === "rename" && editor.columnId === column.id && (
                  <RenameColumnForm
                    initial={column.label}
                    pending={mutation.isPending}
                    cancel={closeEditor}
                    save={(label) =>
                      mutation.mutate(
                        {
                          action: "rename",
                          columnId: column.id,
                          body: { label },
                        },
                        { onSuccess: closeEditor },
                      )
                    }
                  />
                )}
                {cards.length ? (
                  <ul className="board-cards">
                    {cards.map((card) => (
                      <li key={card.id}>
                        <ProjectBoardCard
                          card={card}
                          columnRole={column.role}
                          columns={board.columns}
                          workspaceId={workspaceId}
                          projectId={projectId}
                          api={api}
                          connection={connection}
                          cardHref={cardHref}
                          openspecHref={openspecHref}
                          onFinish={(target, opener) =>
                            openFinish(target, opener)
                          }
                          extraActions={
                            options.runs && (
                              <IconButton
                                label={ui.boardRun}
                                title={
                                  card.description?.trim()
                                    ? ui.boardRun
                                    : ui.boardRunDescriptionRequired
                                }
                                aria-disabled={
                                  mutation.isPending ||
                                  !options.types.includes(
                                    card.task_type ?? "task",
                                  ) ||
                                  !card.description?.trim() ||
                                  (options.relations && boardIsBlocked(card))
                                }
                                aria-describedby={
                                  !card.description?.trim()
                                    ? "board-run-description-rule"
                                    : undefined
                                }
                                onClick={(event) => {
                                  if (
                                    event.currentTarget.getAttribute(
                                      "aria-disabled",
                                    ) !== "true"
                                  )
                                    openRun(card, event.currentTarget);
                                }}
                              >
                                <MaterialSymbol name="play_arrow" />
                              </IconButton>
                            )
                          }
                          summaries={options.summaries}
                          linkedSessions={options.taskSessionLinks}
                          renderLinkedSessions={
                            options.taskSessionLinks
                              ? () => (
                                  <ExpandedBoardLinkedSessions
                                    api={api}
                                    baseUrl={baseUrl}
                                    workspaceId={workspaceId}
                                    projectId={projectId}
                                    cardId={card.id}
                                  />
                                )
                              : undefined
                          }
                          renderHistory={
                            options.runs
                              ? () => (
                                  <ExpandedBoardRuns
                                    api={api}
                                    baseUrl={baseUrl}
                                    workspaceId={workspaceId}
                                    projectId={projectId}
                                    cardId={card.id}
                                    results={options.results}
                                  />
                                )
                              : undefined
                          }
                          href={cardHref(card.id)}
                          cardRef={card.id === cardId ? target : undefined}
                          transitions={board.transitions}
                          types={options.types}
                          pending={mutation.isPending || Boolean(editor)}
                          move={(id, action) =>
                            mutation.mutate({ action, cardId: id })
                          }
                          changeType={
                            options.runs
                              ? (id, task_type) =>
                                  mutation.mutate({
                                    action: "type",
                                    cardId: id,
                                    body: { task_type },
                                  })
                              : undefined
                          }
                          selected={card.id === cardId}
                        />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="board-column-empty">{ui.noBoardCards}</p>
                )}
                {column.role === "backlog" && editor?.kind === "create" && (
                  <CreateCardForm
                    taskTypes={options.runs}
                    ideasEnabled={options.ideas}
                    reviewEnabled={options.review}
                    debateEnabled={options.debate}
                    pending={mutation.isPending}
                    cancel={closeEditor}
                    save={(body) =>
                      mutation.mutate(
                        { action: "create", body },
                        { onSuccess: closeEditor },
                      )
                    }
                  />
                )}
              </section>
            );
          })}
        </div>
      </section>
      <span className="sr-only" id="board-run-description-rule">
        {ui.boardRunDescriptionRequired}
      </span>
    </section>
  );
}
