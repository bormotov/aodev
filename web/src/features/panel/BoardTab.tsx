import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  createApi,
  createRootApi,
  type Problem,
} from "../../api/client";
import type { components } from "../../api/schema";
import { type OpenSpecSelection, routeHref } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import {
  BoardCardContent,
  type CardAction,
} from "../projects/BoardCardContent";
import { useBoardFinishDialog } from "../projects/BoardFinishDialog";
import { CreateCardForm, RenameColumnForm } from "../projects/BoardForms";
import { useBoardRunDialog } from "../projects/BoardRunDialog";
import { BoardScenarioResult } from "../projects/BoardSessionLinks";
import {
  type BoardCard,
  boardPartition,
  boardWorkflowRetiredMessage,
} from "../projects/boardPresentation";
import {
  boardAccessError,
  boardKey,
  sessionTasksKey,
  type TaskChatTurn,
  takeProjectBoardCardIntoChat,
  useBoardCard,
  useBoardMutation,
  useBoardRuns,
  useProjectBoard,
} from "../projects/useProjectBoard";
import { projectWorkspaceId } from "../projects/useProjects";

/**
 * Board content shared by the session panel and project navigation.
 */
export function BoardTab({
  connection,
  onUnauthorized,
  workspaceId,
  projectId,
  projectName,
  cardId,
  cardHref,
  boardHref,
  session,
  sessionHref,
  onTakeIntoChat,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  workspaceId: string;
  projectId: string;
  projectName?: string;
  cardId?: string;
  cardHref: (id: string) => string;
  boardHref: string;
  session?: components["schemas"]["Session"];
  sessionHref: (id: string) => string;
  onTakeIntoChat?: (turn: TaskChatTurn, text: string) => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const workflowApi = useMemo(
    () => createRootApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection.baseUrl, connection.token, onUnauthorized],
  );
  const cache = useQueryClient();
  const [accessLost, setAccessLost] = useState(false);
  const taskResultHistory = connection.capabilities.includes(
    "task-result-history",
  );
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
    initialMembers: session?.session_participants,
    onNavigate: (id) => {
      window.location.hash = sessionHref(id);
    },
  });
  const openspecHref = session
    ? (selection: OpenSpecSelection) =>
        routeHref({
          name: "session",
          sessionId: session.id,
          panelTab: "openspec",
          ...selection,
        })
    : undefined;
  const [editor, setEditor] = useState<
    { kind: "create" } | { kind: "rename"; columnId: string } | null
  >(null);
  const takeAttempts = useRef(
    new Map<string, { fingerprint: string; requestId: string }>(),
  );
  const [takingCards, setTakingCards] = useState<Set<string>>(() => new Set());
  const [takeError, setTakeError] = useState<{
    problem?: Problem;
    failed: boolean;
  }>();
  const enabled = !accessLost && projectWorkspaceId(connection) === workspaceId;
  const query = useProjectBoard(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled,
  );
  const cardQuery = useBoardCard(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled ? cardId : undefined,
  );
  const mutation = useBoardMutation(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    { taskResultHistory, workflowApi },
  );
  const taskSessionLinks =
    connection.capabilities.includes("task-session-links");
  const canTakeIntoChat = Boolean(
    taskSessionLinks &&
      session &&
      session.project_id === projectId &&
      !session.assignment &&
      !session.active_turn_id &&
      !session.waiting_for_user &&
      session.scenario?.status !== "running",
  );
  const takeIntoChat = (card: BoardCard) => {
    if (!canTakeIntoChat || !session || takingCards.has(card.id)) return;
    const fingerprint = [
      session.id,
      card.id,
      card.title,
      card.description ?? "",
    ].join("\u0000");
    let attempt = takeAttempts.current.get(card.id);
    if (!attempt || attempt.fingerprint !== fingerprint) {
      attempt = {
        fingerprint,
        requestId: Array.from(
          crypto.getRandomValues(new Uint8Array(16)),
          (byte) => byte.toString(16).padStart(2, "0"),
        ).join(""),
      };
      takeAttempts.current.set(card.id, attempt);
    }
    const { requestId } = attempt;
    const literal = card.description?.trim()
      ? `${card.title}\n\n${card.description}`
      : card.title;
    setTakingCards((current) => new Set(current).add(card.id));
    setTakeError(undefined);
    void takeProjectBoardCardIntoChat(
      api,
      workflowApi,
      taskResultHistory,
      workspaceId,
      projectId,
      card.id,
      {
        session_id: session.id,
        request_id: requestId,
      },
    )
      .then((turn) => {
        takeAttempts.current.delete(card.id);
        onTakeIntoChat?.(turn, literal);
        void Promise.all([
          cache.invalidateQueries({
            queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
          }),
          cache.invalidateQueries({
            queryKey: sessionTasksKey(
              connection.baseUrl,
              workspaceId,
              session.id,
            ),
          }),
          cache.invalidateQueries({ queryKey: ["session", session.id] }),
          cache.invalidateQueries({ queryKey: ["sessions"] }),
        ]);
      })
      .catch((error: unknown) => {
        setTakeError({
          problem: error instanceof ApiError ? error.problem : undefined,
          failed: true,
        });
      })
      .finally(() => {
        setTakingCards((current) => {
          const next = new Set(current);
          next.delete(card.id);
          return next;
        });
      });
  };
  const runEnabled = connection.capabilities.includes("project-board-runs");
  const ideasEnabled =
    runEnabled && connection.capabilities.includes("scenario-runs-ideas");
  const reviewEnabled =
    runEnabled && connection.capabilities.includes("scenario-runs-review");
  const debateEnabled =
    runEnabled && connection.capabilities.includes("scenario-runs-debate");
  const resultsEnabled = ideasEnabled || reviewEnabled || debateEnabled;
  const runs = useBoardRuns(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    cardId,
    enabled && runEnabled,
  );
  const errorDeniesAccess =
    boardAccessError(query.error) ||
    boardAccessError(cardQuery.error) ||
    boardAccessError(mutation.error);

  useEffect(() => {
    if (errorDeniesAccess) setAccessLost(true);
  }, [errorDeniesAccess]);
  useEffect(() => {
    if (accessLost) {
      cache.removeQueries({
        queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
      });
    }
  }, [accessLost, cache, connection.baseUrl, workspaceId, projectId]);
  useEffect(() => {
    if (!enabled || errorDeniesAccess) return;
    const refreshVisible = () => {
      if (document.visibilityState === "hidden") return;
      void cache.refetchQueries(
        {
          queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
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
  }, [
    cache,
    connection.baseUrl,
    enabled,
    errorDeniesAccess,
    projectId,
    workspaceId,
  ]);

  const board =
    enabled && !errorDeniesAccess && query.isFetchedAfterMount && !query.isError
      ? query.data
      : undefined;
  const card =
    board && cardQuery.isFetchedAfterMount && !cardQuery.isError
      ? cardQuery.data
      : undefined;
  const closeEditor = () => {
    setEditor(null);
    mutation.reset();
  };
  const move = (targetId: string, action: CardAction) =>
    mutation.mutate({ action, cardId: targetId });

  if (!enabled) {
    return (
      <ProblemNotice
        message={
          cardId ? ui.projectBoardCardUnavailable : ui.projectBoardUnavailable
        }
      />
    );
  }
  if (query.isError || cardQuery.isError) {
    return (
      <>
        <ProblemNotice
          message={
            cardId ? ui.projectBoardCardLoadError : ui.projectBoardLoadError
          }
        />
        <Button
          disabled={query.isFetching || cardQuery.isFetching}
          onClick={() => {
            if (query.isError) void query.refetch();
            if (cardQuery.isError) void cardQuery.refetch();
          }}
        >
          {ui.retry}
        </Button>
      </>
    );
  }
  if (!board || (cardId && !card)) {
    return (
      <output>
        {cardId ? ui.loadingProjectBoardCard : ui.loadingProjectBoard}
      </output>
    );
  }
  return (
    <>
      <a
        className="board-full-link"
        href={routeHref({
          name: "project-workspace",
          projectId,
          tab: "board",
          cardId,
        })}
      >
        <MaterialSymbol name="open_in_new" size={16} /> {ui.openProjectBoard}
      </a>
      {mutation.isError &&
        (() => {
          const problem =
            mutation.error instanceof ApiError
              ? mutation.error.problem
              : undefined;
          const retired = boardWorkflowRetiredMessage(problem);
          return (
            <ProblemNotice
              problem={retired ? undefined : problem}
              message={retired ?? ui.projectBoardSaveError}
            />
          );
        })()}
      {takeError?.failed &&
        (() => {
          const retired = boardWorkflowRetiredMessage(takeError.problem);
          return (
            <ProblemNotice
              problem={retired ? undefined : takeError.problem}
              message={retired ?? ui.takeIntoChatError}
            />
          );
        })()}
      {dialog}
      {finishDialog}
      {cardId ? (
        <div className="board-detail">
          <p>
            <a href={boardHref}>{ui.projectBoard}</a>
          </p>
          {card && (
            <article className="board-card board-card-detail">
              <p className="board-card-column">
                {
                  board.columns.find((column) => column.id === card.column_id)
                    ?.label
                }
              </p>
              <h2>{card.title}</h2>
              <BoardCardContent
                api={api}
                connection={connection}
                card={card}
                board={board}
                workspaceId={workspaceId}
                pending={mutation.isPending}
                move={move}
                cardHref={cardHref}
                openspecHref={openspecHref}
                onFinish={(target, opener) => openFinish(target, opener)}
                href={cardHref(card.id)}
                takeIntoChat={
                  canTakeIntoChat
                    ? {
                        pending: takingCards.has(card.id),
                        onTake: () => takeIntoChat(card),
                      }
                    : undefined
                }
                runEnabled={runEnabled}
                ideasEnabled={ideasEnabled}
                reviewEnabled={reviewEnabled}
                debateEnabled={debateEnabled}
                runs={runs.data?.items}
                renderResult={
                  resultsEnabled
                    ? (id, taskType) => (
                        <BoardScenarioResult
                          api={api}
                          workspaceId={workspaceId}
                          projectId={projectId}
                          resultId={id}
                          type={taskType ?? "ideas"}
                        />
                      )
                    : undefined
                }
                sessionHref={sessionHref}
                onTypeChange={(taskType) =>
                  mutation.mutate({
                    action: "type",
                    cardId: card.id,
                    body: { task_type: taskType },
                  })
                }
                onRun={(event) => openRun(card, event.currentTarget)}
              />
            </article>
          )}
        </div>
      ) : (
        <>
          <div className="board-panel-heading">
            <h2>
              {projectName
                ? ui.namedProjectBoard(projectName)
                : ui.projectBoard}
            </h2>
            <IconButton
              label={ui.newBoardCard}
              variant="primary"
              onClick={() => {
                mutation.reset();
                setEditor({ kind: "create" });
              }}
              disabled={!!editor || mutation.isPending}
            >
              <MaterialSymbol name="add" />
            </IconButton>
          </div>
          {editor?.kind === "create" && (
            <CreateCardForm
              taskTypes={runEnabled}
              ideasEnabled={ideasEnabled}
              reviewEnabled={reviewEnabled}
              debateEnabled={debateEnabled}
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
          <div className="board-columns">
            {board.columns.map((column) => {
              const cards = boardPartition(
                board.cards.filter((card) => card.column_id === column.id),
              );
              return (
                <section
                  className="board-column"
                  key={column.id}
                  aria-label={column.label}
                >
                  <div className="board-column-heading">
                    <h2>{column.label}</h2>
                    <IconButton
                      variant="secondary"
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
                  {editor?.kind === "rename" &&
                    editor.columnId === column.id && (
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
                      {cards.map((item) => (
                        <li className="board-card" key={item.id}>
                          <h3>
                            <a href={cardHref(item.id)}>{item.title}</a>
                          </h3>
                          <BoardCardContent
                            api={api}
                            connection={connection}
                            href={cardHref(item.id)}
                            card={item}
                            board={board}
                            workspaceId={workspaceId}
                            pending={mutation.isPending || !!editor}
                            move={move}
                            cardHref={cardHref}
                            openspecHref={openspecHref}
                            onFinish={(target, opener) =>
                              openFinish(target, opener)
                            }
                            takeIntoChat={
                              canTakeIntoChat
                                ? {
                                    pending: takingCards.has(item.id),
                                    onTake: () => takeIntoChat(item),
                                  }
                                : undefined
                            }
                          />
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="board-column-empty">{ui.noBoardCards}</p>
                  )}
                </section>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}
