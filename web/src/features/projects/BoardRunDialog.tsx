import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { pushRoute } from "../../app/routes";
import { ReviewDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BoardRunForm, type InitialBoardRunMember } from "./BoardRunForm";
import {
  type BoardCard,
  boardCapabilities,
  boardWorkflowRetiredMessage,
} from "./boardPresentation";
import {
  boardCardKey,
  boardKey,
  readBoardCard,
  startBoardRun,
} from "./useProjectBoard";

type RunInput = components["schemas"]["ProjectBoardCardRunCreateV2"];

interface BoardRunContext {
  api: ReturnType<typeof createApi>;
  workflowApi: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  workspaceId: string;
  projectId: string;
  initialMembers?: readonly InitialBoardRunMember[];
  onNavigate?: (sessionId: string) => void;
}

interface Invocation {
  card: BoardCard;
  opener: HTMLButtonElement;
}

function BoardRunDialog({
  invocation,
  close,
  api,
  workflowApi,
  connection,
  workspaceId,
  projectId,
  initialMembers,
  onNavigate,
}: BoardRunContext & { invocation: Invocation; close: () => void }) {
  const cache = useQueryClient();
  const [card, setCard] = useState(invocation.card);
  const [pending, setPending] = useState(false);
  const busy = useRef(false);
  const active = useRef(true);
  const [stale, setStale] = useState(false);
  const [refreshFailed, setRefreshFailed] = useState(false);
  const [error, setError] = useState<unknown>();
  const options = boardCapabilities(connection.capabilities);
  const type = card.task_type ?? "task";
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);

  const refreshCard = async () => {
    try {
      const current = await readBoardCard(api, workspaceId, projectId, card.id);
      setCard(current);
      setRefreshFailed(false);
      cache.setQueryData(
        boardCardKey(connection.baseUrl, workspaceId, projectId, card.id),
        current,
      );
      void cache.invalidateQueries({
        queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
        exact: true,
      });
    } catch {
      setRefreshFailed(true);
    }
  };

  const launch = async (body: RunInput) => {
    if (busy.current || refreshFailed || !options.types.includes(type)) return;
    busy.current = true;
    setPending(true);
    setError(undefined);
    setStale(false);
    try {
      const result = await startBoardRun(
        api,
        workflowApi,
        options.taskResultHistory,
        workspaceId,
        projectId,
        card.id,
        body,
      );
      void cache.invalidateQueries({
        queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
      });
      void cache.invalidateQueries({ queryKey: ["sessions"] });
      void cache.invalidateQueries({
        queryKey: ["board-results", workspaceId, projectId],
      });
      if (!active.current) return;
      close();
      if (onNavigate) onNavigate(result.session_id);
      else pushRoute({ name: "session", sessionId: result.session_id });
    } catch (error) {
      if (!active.current) return;
      if (
        error instanceof ApiError &&
        error.problem?.code === "project_board_task_type_conflict"
      ) {
        setStale(true);
        await refreshCard();
      } else {
        setError(error);
        if (
          error instanceof ApiError &&
          error.problem?.code === "board_run_skill_unavailable"
        ) {
          void cache.invalidateQueries({
            queryKey: [
              "board-run-skills",
              connection.baseUrl,
              workspaceId,
              projectId,
            ],
          });
        }
        void cache.invalidateQueries({
          queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
        });
        if (options.results) {
          void cache.invalidateQueries({
            queryKey: ["board-results", workspaceId, projectId],
          });
        }
      }
    } finally {
      busy.current = false;
      if (active.current) setPending(false);
    }
  };

  return (
    <ReviewDialog
      open
      onOpenChange={(open) => {
        if (!open && !busy.current) close();
      }}
      title={ui.boardRunTitle(card.title)}
      description={ui.boardRunInstructions(
        type === "ideas" || type === "review" || type === "debate" ? 2 : 1,
      )}
      className="board-run-dialog"
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        if (invocation.opener.isConnected)
          invocation.opener.focus({ preventScroll: true });
      }}
    >
      <div className="board-run-dialog-body">
        <p>{ui.boardRunCurrentType(ui.boardTaskType(type))}</p>
        {stale && <ProblemNotice message={ui.boardRunStale} />}
        {refreshFailed && (
          <Button
            disabled={pending}
            onClick={() => {
              if (busy.current) return;
              busy.current = true;
              setPending(true);
              void refreshCard().finally(() => {
                busy.current = false;
                setPending(false);
              });
            }}
          >
            {ui.boardRunUpdateType}
          </Button>
        )}
        {error != null &&
          (() => {
            const retired = boardWorkflowRetiredMessage(
              error instanceof ApiError ? error.problem : undefined,
            );
            return (
              <ProblemNotice
                message={retired ?? ui.boardRunFailed}
                problem={
                  retired || !(error instanceof ApiError)
                    ? undefined
                    : error.problem
                }
              />
            );
          })()}
        <BoardRunForm
          api={api}
          baseUrl={connection.baseUrl}
          workspaceId={workspaceId}
          projectId={projectId}
          initialMembers={initialMembers}
          sessionRoles={connection.capabilities.includes("session-roles")}
          taskRunSkill={options.taskResultHistory && options.taskRunSkill}
          description={card.description}
          taskType={type}
          pending={pending}
          blocked={refreshFailed || !options.types.includes(type)}
          resultScope={options.results ? { workspaceId, projectId } : undefined}
          onCancel={() => {
            if (!busy.current) close();
          }}
          onRun={(body) => void launch(body)}
        />
      </div>
    </ReviewDialog>
  );
}

export function useBoardRunDialog(context: BoardRunContext) {
  const [invocation, setInvocation] = useState<Invocation>();
  return {
    openRun: (card: BoardCard, opener: HTMLButtonElement) =>
      setInvocation({ card, opener }),
    dialog: invocation && (
      <BoardRunDialog
        {...context}
        invocation={invocation}
        close={() => setInvocation(undefined)}
      />
    ),
  };
}
