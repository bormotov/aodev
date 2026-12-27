import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import {
  BoardCardContent,
  type CardAction,
} from "../projects/BoardCardContent";
import { CreateCardForm, RenameColumnForm } from "../projects/BoardForms";
import { BoardRunForm } from "../projects/BoardRunForm";
import { ScenarioResultDisclosure } from "../projects/ScenarioResult";
import {
  boardAccessError,
  boardKey,
  startBoardRun,
  useBoardCard,
  useBoardMutation,
  useBoardRuns,
  useProjectBoard,
} from "../projects/useProjectBoard";
import { projectWorkspaceId } from "../projects/useProjects";

/**
 * The project board as it appears in the session panel.
 *
 * The panel owns the page frame; this component keeps the existing board
 * queries, forms and mutations and turns a card selection into a session
 * address instead of a separate board page.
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
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  workspaceId: string;
  projectId: string;
  projectName?: string;
  cardId?: string;
  cardHref: (id: string) => string;
  boardHref: string;
  session: components["schemas"]["Session"];
  sessionHref: (id: string) => string;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const [accessLost, setAccessLost] = useState(false);
  const [runOpen, setRunOpen] = useState(false);
  const [runPending, setRunPending] = useState(false);
  const [runError, setRunError] = useState<unknown>();
  const [editor, setEditor] = useState<
    { kind: "create" } | { kind: "rename"; columnId: string } | null
  >(null);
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
  );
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
    runEnabled,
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
      {mutation.isError && (
        <ProblemNotice
          problem={
            mutation.error instanceof ApiError
              ? mutation.error.problem
              : undefined
          }
          message={ui.projectBoardSaveError}
        />
      )}
      {runError && (
        <ProblemNotice
          message={
            runError instanceof ApiError && runError.status === 409
              ? ui.boardRunStale
              : ui.boardRunFailed
          }
        />
      )}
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
                card={card}
                board={board}
                pending={mutation.isPending}
                move={move}
                href={cardHref(card.id)}
                runEnabled={runEnabled}
                ideasEnabled={ideasEnabled}
                reviewEnabled={reviewEnabled}
                debateEnabled={debateEnabled}
                runs={runs.data?.items}
                renderResult={
                  resultsEnabled
                    ? (id, taskType) => (
                        <ScenarioResultDisclosure
                          api={api}
                          workspaceId={workspaceId}
                          projectId={projectId}
                          resultId={id}
                          kindHint={
                            taskType === "review"
                              ? "review"
                              : taskType === "debate"
                                ? "debate"
                                : "ideas"
                          }
                          summary={
                            taskType === "review"
                              ? ui.reviewResult
                              : taskType === "debate"
                                ? ui.debateResult
                                : ui.ideasResult
                          }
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
                onRun={() => setRunOpen(true)}
                runForm={
                  runOpen && runEnabled ? (
                    <BoardRunForm
                      api={api}
                      resultScope={
                        resultsEnabled ? { workspaceId, projectId } : undefined
                      }
                      session={session}
                      description={card.description}
                      taskType={card.task_type ?? "task"}
                      pending={runPending}
                      onCancel={() => setRunOpen(false)}
                      onRun={(body) => {
                        setRunPending(true);
                        setRunError(undefined);
                        void startBoardRun(
                          api,
                          workspaceId,
                          projectId,
                          card.id,
                          body,
                        )
                          .then((result) => {
                            setRunPending(false);
                            setRunOpen(false);
                            window.location.hash = sessionHref(
                              result.session_id,
                            ).slice(1);
                            void runs.refetch();
                          })
                          .catch((error: unknown) => {
                            setRunPending(false);
                            setRunError(error);
                            if (resultsEnabled) {
                              void cache.invalidateQueries({
                                queryKey: [
                                  "board-results",
                                  workspaceId,
                                  projectId,
                                ],
                              });
                            }
                            void runs.refetch();
                          });
                      }}
                    />
                  ) : undefined
                }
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
            <Button
              variant="primary"
              onClick={() => {
                mutation.reset();
                setEditor({ kind: "create" });
              }}
              disabled={!!editor || mutation.isPending}
            >
              {ui.newBoardCard}
            </Button>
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
              const cards = board.cards.filter(
                (card) => card.column_id === column.id,
              );
              return (
                <section
                  className="board-column"
                  key={column.id}
                  aria-label={column.label}
                >
                  <div className="board-column-heading">
                    <h2>{column.label}</h2>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={ui.renameBoardColumn(column.label)}
                      disabled={!!editor || mutation.isPending}
                      onClick={() => {
                        mutation.reset();
                        setEditor({ kind: "rename", columnId: column.id });
                      }}
                    >
                      {ui.renameColumn}
                    </Button>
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
                            href={cardHref(item.id)}
                            card={item}
                            board={board}
                            pending={mutation.isPending || !!editor}
                            move={move}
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
