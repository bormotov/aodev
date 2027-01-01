import { useId, useState } from "react";
import type { createApi } from "../../api/client";
import { routeHref } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Badge, Button } from "../../components/ui";
import { text as ui } from "../../strings";
import { ProducedTasks } from "./BoardRelations";
import {
  type BoardCard,
  type BoardCardResult,
  type BoardWorker,
  boardActorLabel,
  boardWorkerIdentity,
  boardWorkerInitiator,
  boardWorkerOriginLabel,
  boardWorkerTime,
} from "./boardPresentation";
import { RequestedSkill } from "./RequestedSkill";
import { ScenarioResultDisclosure } from "./ScenarioResult";
import { boardAccessError, useBoardCardResults } from "./useProjectBoard";

const defaultSessionHref = (sessionId: string) =>
  routeHref({ name: "session", sessionId });

function sessionAvailable(
  item: Pick<BoardCardResult | BoardWorker, "session_id" | "session_available">,
): boolean {
  return item.session_available !== false;
}

export function WorkerSessionLink({
  worker,
  sessionHref = defaultSessionHref,
}: {
  worker: BoardWorker;
  sessionHref?: (id: string) => string;
}) {
  if (!worker.session_id) return null;
  if (!sessionAvailable(worker)) {
    return (
      <span className="board-worker-unavailable">{ui.boardRunUnavailable}</span>
    );
  }
  return <a href={sessionHref(worker.session_id)}>{ui.boardWorkerOpenChat}</a>;
}

export function BoardWorkStatus({
  workers,
  stalled,
  sessionHref = defaultSessionHref,
}: {
  workers: readonly BoardWorker[] | undefined;
  stalled: boolean;
  sessionHref?: (id: string) => string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (stalled) {
    return (
      <p className="board-stalled-warning" role="alert">
        {ui.boardNoActiveWorkers}
      </p>
    );
  }
  if (!workers?.length) return null;
  const individual =
    workers.length === 1 && (workers[0].roster?.length ?? 0) <= 1
      ? boardWorkerIdentity(workers[0])
      : undefined;
  return (
    <section className="board-workers" aria-label={ui.boardActiveWorkers}>
      <button
        type="button"
        className="chip board-worker-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((value) => !value)}
      >
        <MaterialSymbol name="pan_tool_alt" size={16} />
        <strong className="board-worker-count">{workers.length}</strong>{" "}
        <span>{ui.boardActiveWorkerUnit(workers.length)}</span>
        {individual && <span>{ui.boardWorkingOn(individual)}</span>}
      </button>
      <div id={id} hidden={!open}>
        {open && (
          <ul className="board-worker-list">
            {workers.map((worker) => {
              const initiator = boardWorkerInitiator(worker);
              return (
                <li key={worker.id} className="board-worker-item">
                  <div className="board-worker-summary">
                    <strong>{boardWorkerIdentity(worker)}</strong>
                    <span>{boardWorkerOriginLabel(worker.origin)}</span>
                    {worker.scenario_controlled && (
                      <Badge tone="info">{ui.boardWorkerScenario}</Badge>
                    )}
                  </div>
                  <div className="board-worker-meta">
                    <time dateTime={worker.started_at}>
                      {boardWorkerTime(worker.started_at)}
                    </time>
                    {initiator && <span>{ui.boardStartedBy(initiator)}</span>}
                    <WorkerSessionLink
                      worker={worker}
                      sessionHref={sessionHref}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}

function resultOutcomeLabel(outcome: BoardCardResult["outcome"]): string {
  switch (outcome) {
    case "completed":
      return ui.boardResultCompleted;
    case "failed":
      return ui.boardResultFailed;
    case "cancelled":
      return ui.boardResultCancelled;
  }
}

function resultOutcomeTone(
  outcome: BoardCardResult["outcome"],
): "success" | "danger" | "warning" {
  if (outcome === "completed") return "success";
  if (outcome === "failed") return "danger";
  return "warning";
}

function BoardResultItem({
  api,
  workspaceId,
  projectId,
  result,
  relations,
  cardHref,
  sessionHref,
}: {
  api: ReturnType<typeof createApi>;
  workspaceId: string;
  projectId: string;
  result: BoardCardResult;
  relations: BoardCard["relations"];
  cardHref: (id: string) => string;
  sessionHref: (id: string) => string;
}) {
  const initiator = result.worker && boardWorkerInitiator(result.worker);
  return (
    <li className="board-result-item" data-outcome={result.outcome}>
      <div className="board-result-heading">
        <Badge tone={resultOutcomeTone(result.outcome)}>
          {resultOutcomeLabel(result.outcome)}
        </Badge>
        <time dateTime={result.created_at}>
          {boardWorkerTime(result.created_at)}
        </time>
      </div>
      <div className="board-result-attribution">
        {result.author && (
          <span>{ui.boardResultBy(boardActorLabel(result.author))}</span>
        )}
        {result.worker && (
          <span>
            {ui.boardResultWorker(
              boardWorkerIdentity(result.worker),
              boardWorkerOriginLabel(result.worker.origin),
            )}
          </span>
        )}
        {initiator && <span>{ui.boardStartedBy(initiator)}</span>}
      </div>
      {(result.skill_name || result.skill_ref) && (
        <div className="board-result-skill">
          <RequestedSkill
            skillName={result.skill_name}
            skillRef={result.skill_ref}
          />
        </div>
      )}
      {result.summary && (
        <p className="board-result-summary">{result.summary}</p>
      )}
      <ProducedTasks
        card={{ relations }}
        resultId={result.id}
        cardHref={cardHref}
      />
      {result.document && (
        <div className="board-result-document">
          <ScenarioResultDisclosure
            api={api}
            workspaceId={workspaceId}
            projectId={projectId}
            resultId={result.document.id}
            kindHint={result.document.kind}
            summary={ui.boardResultDocument(result.document.kind)}
          />
        </div>
      )}
      {result.session_id &&
        (sessionAvailable(result) ? (
          <a
            className="board-result-conversation"
            href={sessionHref(result.session_id)}
          >
            {ui.boardResultConversation}
          </a>
        ) : (
          <span className="board-worker-unavailable">
            {ui.boardRunUnavailable}
          </span>
        ))}
    </li>
  );
}

function BoardResultsList({
  api,
  baseUrl,
  workspaceId,
  projectId,
  cardId,
  relations,
  cardHref,
  sessionHref,
}: {
  api: ReturnType<typeof createApi>;
  baseUrl: string;
  workspaceId: string;
  projectId: string;
  cardId: string;
  relations: BoardCard["relations"];
  cardHref: (id: string) => string;
  sessionHref: (id: string) => string;
}) {
  const query = useBoardCardResults(
    api,
    baseUrl,
    workspaceId,
    projectId,
    cardId,
    true,
    true,
  );
  if (boardAccessError(query.error))
    return <ProblemNotice message={ui.boardResultsLoadError} />;
  if (query.isError)
    return (
      <ProblemNotice
        message={ui.boardResultsLoadError}
        onRetry={() => void query.refetch()}
      />
    );
  if (!query.isFetchedAfterMount || !query.data)
    return <output>{ui.boardResultsLoading}</output>;
  const items = query.data.pages.flatMap((page) => page.items);
  if (!items.length) return <p>{ui.boardNoResults}</p>;
  return (
    <>
      <ul className="board-result-list">
        {items.map((result) => (
          <BoardResultItem
            key={result.id}
            api={api}
            workspaceId={workspaceId}
            projectId={projectId}
            result={result}
            relations={relations}
            cardHref={cardHref}
            sessionHref={sessionHref}
          />
        ))}
      </ul>
      {query.hasNextPage && (
        <Button
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {query.isFetchingNextPage
            ? ui.boardResultsLoadingMore
            : ui.boardResultsMore}
        </Button>
      )}
    </>
  );
}

export function BoardResultsSection({
  api,
  baseUrl,
  workspaceId,
  projectId,
  card,
  cardHref = () => "",
  sessionHref = defaultSessionHref,
}: {
  api: ReturnType<typeof createApi>;
  baseUrl: string;
  workspaceId: string;
  projectId: string;
  card: Pick<BoardCard, "id" | "result_count" | "relations">;
  cardHref?: (id: string) => string;
  sessionHref?: (id: string) => string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const count = card.result_count ?? 0;
  return (
    <section className="board-results" aria-label={ui.boardResults}>
      <button
        type="button"
        className="chip board-results-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((value) => !value)}
      >
        <MaterialSymbol name="description" size={16} />
        <span>{ui.boardResultsCount(count)}</span>
      </button>
      <div id={id} hidden={!open}>
        {open && (
          <BoardResultsList
            api={api}
            baseUrl={baseUrl}
            workspaceId={workspaceId}
            projectId={projectId}
            cardId={card.id}
            relations={card.relations}
            cardHref={cardHref}
            sessionHref={sessionHref}
          />
        )}
      </div>
    </section>
  );
}
