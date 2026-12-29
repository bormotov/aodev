import { useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import { ActionButton, FormActions } from "../../components/actions";
import { ReviewDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import {
  type BoardCard,
  type BoardSnapshot,
  type BoardWorker,
  boardEligibleWorkers,
  boardWorkerIdentity,
  boardWorkerOriginLabel,
} from "./boardPresentation";
import {
  boardCardKey,
  boardKey,
  cardResultsKey,
  finishBoardCardWork,
  newBoardRequestId,
  readBoardCard,
} from "./useProjectBoard";

type Api = ReturnType<typeof createApi>;

function workerTargetLabel(worker: BoardWorker): string {
  return [
    boardWorkerIdentity(worker),
    boardWorkerOriginLabel(worker.origin),
    new Date(worker.started_at).toLocaleString(),
  ].join(" · ");
}

interface BoardFinishContext {
  api: Api;
  workflowApi: Api;
  connection: ConnectionInfo;
  workspaceId: string;
  projectId: string;
}

interface Invocation {
  card: BoardCard;
  opener: HTMLButtonElement;
}

function BoardFinishDialog({
  invocation,
  close,
  api,
  workflowApi,
  connection,
  workspaceId,
  projectId,
}: BoardFinishContext & {
  invocation: Invocation;
  close: () => void;
}) {
  const cache = useQueryClient();
  const initialWorkers = boardEligibleWorkers(invocation.card);
  const [card, setCard] = useState(invocation.card);
  const [selectedWorkerId, setSelectedWorkerId] = useState(() =>
    initialWorkers.length === 1 ? initialWorkers[0].id : "",
  );
  const [summary, setSummary] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>();
  const [conflict, setConflict] = useState(false);
  const busy = useRef(false);
  const active = useRef(true);
  const attempt = useRef<{ fingerprint: string; requestId: string } | null>(
    null,
  );
  const formId = useId();
  const targetName = useId();
  const workers = boardEligibleWorkers(card);
  const selected = workers.find((worker) => worker.id === selectedWorkerId);
  const valid = !!selected && !!summary.trim();

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);

  const refreshCard = async () => {
    const current = await readBoardCard(api, workspaceId, projectId, card.id);
    if (!active.current) return;
    setCard(current);
    cache.setQueryData(
      boardCardKey(connection.baseUrl, workspaceId, projectId, card.id),
      current,
    );
    cache.setQueryData<BoardSnapshot>(
      boardKey(connection.baseUrl, workspaceId, projectId),
      (existing) =>
        existing
          ? {
              ...existing,
              cards: existing.cards.map((item) =>
                item.id === card.id ? current : item,
              ),
            }
          : existing,
    );
    setSelectedWorkerId((currentId) =>
      boardEligibleWorkers(current).some((worker) => worker.id === currentId)
        ? currentId
        : "",
    );
  };

  const submit = async () => {
    if (busy.current || !selected || !summary.trim()) return;
    const workerId = selected.id;
    const trimmed = summary.trim();
    const fingerprint = `${card.id}\u0000${workerId}\u0000${trimmed}`;
    if (!attempt.current || attempt.current.fingerprint !== fingerprint) {
      attempt.current = {
        fingerprint,
        requestId: newBoardRequestId(),
      };
    }
    busy.current = true;
    setPending(true);
    setError(undefined);
    setConflict(false);
    try {
      const receipt = await finishBoardCardWork(
        workflowApi,
        workspaceId,
        projectId,
        card.id,
        {
          request_id: attempt.current.requestId,
          worker_id: workerId,
          summary: trimmed,
        },
      );
      cache.setQueryData<BoardSnapshot>(
        boardKey(connection.baseUrl, workspaceId, projectId),
        (existing) =>
          existing
            ? {
                ...existing,
                cards: existing.cards.map((item) =>
                  item.id === card.id ? receipt.card : item,
                ),
              }
            : existing,
      );
      cache.setQueryData(
        boardCardKey(connection.baseUrl, workspaceId, projectId, card.id),
        receipt.card,
      );
      void cache.invalidateQueries({
        queryKey: cardResultsKey(
          connection.baseUrl,
          workspaceId,
          projectId,
          card.id,
        ),
      });
      void cache.invalidateQueries({
        queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
      });
      if (!active.current) return;
      close();
    } catch (caught) {
      if (!active.current) return;
      setError(caught);
      const workerConflict =
        caught instanceof ApiError &&
        caught.problem?.code === "board_worker_conflict";
      setConflict(workerConflict);
      if (
        workerConflict ||
        (caught instanceof ApiError && caught.status === 409)
      ) {
        try {
          await refreshCard();
        } catch {
          // Keep the conflict explanation and the entered text visible.
        }
      }
    } finally {
      busy.current = false;
      if (active.current) setPending(false);
    }
  };

  let errorNotice = null;
  if (error) {
    if (
      error instanceof ApiError &&
      error.problem?.code === "board_workflow_version_retired"
    ) {
      errorNotice = (
        <ProblemNotice
          message={ui.boardWorkflowRetired(error.problem.detail)}
        />
      );
    } else if (conflict) {
      errorNotice = <ProblemNotice message={ui.boardFinishConflict} />;
    } else {
      errorNotice = (
        <ProblemNotice
          message={ui.boardFinishFailed}
          problem={error instanceof ApiError ? error.problem : undefined}
        />
      );
    }
  }

  return (
    <ReviewDialog
      open
      onOpenChange={(open) => {
        if (!open && !busy.current) close();
      }}
      title={ui.boardFinishTitle(card.title)}
      description={ui.boardFinishInstructions}
      className="board-finish-dialog"
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        if (invocation.opener.isConnected)
          invocation.opener.focus({ preventScroll: true });
      }}
    >
      <form
        id={formId}
        className="board-finish-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <p className="board-finish-task">{card.title}</p>
        {card.description && (
          <p className="board-card-description">{card.description}</p>
        )}
        <fieldset className="board-finish-targets">
          <legend>{ui.boardFinishTarget}</legend>
          {workers.length === 0 ? (
            <p>{ui.boardFinishNoWorkers}</p>
          ) : (
            workers.map((worker) => (
              <label key={worker.id}>
                <input
                  type="radio"
                  name={targetName}
                  value={worker.id}
                  checked={selectedWorkerId === worker.id}
                  disabled={pending}
                  onChange={() => setSelectedWorkerId(worker.id)}
                />
                <span>{workerTargetLabel(worker)}</span>
              </label>
            ))
          )}
        </fieldset>
        <label>
          {ui.boardFinishSummary}
          <textarea
            value={summary}
            onChange={(event) => setSummary(event.target.value)}
            disabled={pending}
            required
            rows={4}
          />
        </label>
        {!summary.trim() && <p>{ui.boardFinishSummaryRequired}</p>}
        {errorNotice}
      </form>
      <FormActions
        optOut={
          <ActionButton
            icon={<X size={16} />}
            disabled={pending}
            onClick={() => {
              if (!busy.current) close();
            }}
            data-dialog-cancel
          >
            {ui.cancel}
          </ActionButton>
        }
      >
        <ActionButton
          icon={<Check size={16} />}
          type="submit"
          form={formId}
          variant="primary"
          disabled={pending || !valid}
          aria-busy={pending || undefined}
        >
          {ui.finishBoardCard}
        </ActionButton>
      </FormActions>
    </ReviewDialog>
  );
}

export function useBoardFinishDialog(context: BoardFinishContext) {
  const [invocation, setInvocation] = useState<Invocation>();
  return {
    openFinish: (card: BoardCard, opener: HTMLButtonElement) =>
      setInvocation({ card, opener }),
    dialog: invocation && (
      <BoardFinishDialog
        {...context}
        invocation={invocation}
        close={() => setInvocation(undefined)}
      />
    ),
  };
}
