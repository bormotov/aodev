import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import { Page } from "../../app/Page";
import { routeHref } from "../../app/routes";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BoardCardContent, type CardAction } from "./BoardCardContent";
import { CreateCardForm, RenameColumnForm } from "./BoardForms";
import {
  boardAccessError,
  boardKey,
  useBoardCard,
  useBoardMutation,
  useProjectBoard,
} from "./useProjectBoard";
import {
  projectWorkspaceId,
  supportsProjectBoard,
  useProject,
} from "./useProjects";

const projectsLink = {
  label: ui.projects,
  href: routeHref({ name: "projects" }),
};

export function ProjectBoard({
  connection,
  onUnauthorized,
  workspaceId,
  projectId,
  cardId,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  workspaceId: string;
  projectId: string;
  cardId?: string;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const [accessLost, setAccessLost] = useState(false);
  const [editor, setEditor] = useState<
    { kind: "create" } | { kind: "rename"; columnId: string } | null
  >(null);
  const supported =
    supportsProjectBoard(connection) &&
    projectWorkspaceId(connection) === workspaceId;
  const enabled = supported && !accessLost;
  const project = useProject(api, connection, enabled ? projectId : null);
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
  const errorDeniesAccess =
    boardAccessError(query.error) ||
    boardAccessError(cardQuery.error) ||
    boardAccessError(mutation.error) ||
    boardAccessError(project.error);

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
  const move = (cardId: string, action: CardAction) =>
    mutation.mutate({ action, cardId });
  const boardTitle = project.data
    ? ui.namedProjectBoard(project.data.name)
    : ui.projectBoard;

  const breadcrumbs = cardId
    ? [
        projectsLink,
        {
          label: boardTitle,
          href: routeHref({ name: "project-board", workspaceId, projectId }),
        },
      ]
    : [projectsLink];
  const cardHref = (id: string) =>
    routeHref({ name: "project-card", workspaceId, projectId, cardId: id });
  return (
    <Page
      title={cardId ? (card?.title ?? ui.projectBoardCard) : boardTitle}
      breadcrumbs={breadcrumbs}
      actions={
        board &&
        !cardId && (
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
        )
      }
    >
      {!enabled || errorDeniesAccess ? (
        <ProblemNotice
          message={
            cardId ? ui.projectBoardCardUnavailable : ui.projectBoardUnavailable
          }
        />
      ) : query.isError || cardQuery.isError ? (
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
      ) : !board || (cardId && !card) ? (
        <output>
          {cardId ? ui.loadingProjectBoardCard : ui.loadingProjectBoard}
        </output>
      ) : (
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
          {card && (
            <article className="board-card board-card-detail">
              <p className="board-card-column">
                {
                  board.columns.find((column) => column.id === card.column_id)
                    ?.label
                }
              </p>
              <BoardCardContent
                card={card}
                board={board}
                pending={mutation.isPending}
                move={move}
                href={cardHref(card.id)}
              />
            </article>
          )}
          {!cardId && editor?.kind === "create" && (
            <CreateCardForm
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
          {!cardId && (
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
                        {cards.map((card) => (
                          <li className="board-card" key={card.id}>
                            <h3>
                              <a href={cardHref(card.id)}>{card.title}</a>
                            </h3>
                            <BoardCardContent
                              href={cardHref(card.id)}
                              card={card}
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
          )}
        </>
      )}
    </Page>
  );
}
