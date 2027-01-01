import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import type { createApi } from "../../api/client";
import { type OpenSpecSelection, routeHref } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Badge, Button, IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import {
  BoardArtifactGroups,
  BoardResultArtifacts,
  boardArtifactActionHint,
  boardArtifactSelection,
} from "./BoardArtifacts";
import { ProducedTasks } from "./BoardRelations";
import {
  type BoardCard,
  type BoardCardResult,
  type BoardOutputPreview,
  type BoardResultPreview,
  type BoardWorker,
  boardActorLabel,
  boardWorkerIdentity,
  boardWorkerInitiator,
  boardWorkerOriginLabel,
  boardWorkerTime,
} from "./boardPresentation";
import {
  type InlineCollectionGroup,
  InlineCollectionRow,
} from "./InlineCollection";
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

function resultAttribution(
  result: Pick<BoardResultPreview, "author" | "worker">,
): string[] {
  const labels: string[] = [];
  if (result.author)
    labels.push(ui.boardResultBy(boardActorLabel(result.author)));
  if (result.worker) {
    const identity = boardWorkerIdentity(result.worker);
    if (identity)
      labels.push(
        ui.boardResultWorker(
          identity,
          boardWorkerOriginLabel(result.worker.origin),
        ),
      );
  }
  return labels;
}

/** Native and accessible hint for one bounded result preview. */
export function resultPreviewHint(result: BoardResultPreview): string {
  return [
    result.summary_excerpt ?? resultOutcomeLabel(result.outcome),
    ...resultAttribution(result),
    boardWorkerTime(result.created_at),
  ].join(" · ");
}

function ResultPreviewIcon({
  result,
  historyId,
  historyOpen,
  openHistory,
}: {
  result: BoardResultPreview;
  historyId: string;
  historyOpen: boolean;
  openHistory: () => void;
}) {
  const hint = resultPreviewHint(result);
  return (
    <IconButton
      className="board-collection-preview board-result-preview"
      variant="secondary"
      label={hint}
      aria-controls={historyId}
      aria-expanded={historyOpen}
      onClick={openHistory}
    >
      <MaterialSymbol name="description" />
    </IconButton>
  );
}

function OutputPreviewIcon({
  output,
  openspecHref,
}: {
  output: BoardOutputPreview;
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  const hint = boardArtifactActionHint(output.artifact, openspecHref);
  if (output.artifact.status === "available" && openspecHref) {
    return (
      <a
        className="icon-btn board-collection-preview board-output-preview"
        href={openspecHref(boardArtifactSelection(output.artifact.reference))}
        title={hint}
        aria-label={hint}
      >
        <MaterialSymbol name="attach_file" />
      </a>
    );
  }
  return (
    <IconButton
      className="board-collection-preview board-output-preview"
      variant="secondary"
      label={hint}
      disabled
    >
      <MaterialSymbol name="attach_file" />
    </IconButton>
  );
}

type ResultsQuery = ReturnType<typeof useBoardCardResults>;

function loadedResults(query: ResultsQuery): BoardCardResult[] {
  return query.data?.pages.flatMap((page) => page.items) ?? [];
}

function retryResults(query: ResultsQuery) {
  return query.isFetchNextPageError ? query.fetchNextPage() : query.refetch();
}

/**
 * Shared loading, error and retry state for every disclosure reading the one
 * lazy cursor query of a card.
 */
function ResultsContent({
  query,
  children,
}: {
  query: ResultsQuery;
  children: () => ReactNode;
}) {
  if (boardAccessError(query.error))
    return <ProblemNotice message={ui.boardResultsLoadError} />;
  if (query.isError)
    return (
      <ProblemNotice
        message={ui.boardResultsLoadError}
        onRetry={() => void retryResults(query)}
      />
    );
  if (!query.isFetchedAfterMount || !query.data)
    return <output>{ui.boardResultsLoading}</output>;
  return <>{children()}</>;
}

function ResultsPageFooter({ query }: { query: ResultsQuery }) {
  if (query.isError) return null;
  if (query.hasNextPage)
    return (
      <Button
        disabled={query.isFetchingNextPage}
        onClick={() => void query.fetchNextPage()}
      >
        {query.isFetchingNextPage
          ? ui.boardResultsLoadingMore
          : ui.boardResultsMore}
      </Button>
    );
  return <p className="board-preview-note">{ui.boardResultsEnd}</p>;
}

function ResultTextList({ query }: { query: ResultsQuery }) {
  return (
    <ResultsContent query={query}>
      {() => {
        const results = loadedResults(query);
        return (
          <>
            {results.length ? (
              <ul className="board-preview-list">
                {results.map((result) => (
                  <li
                    key={result.id}
                    className="board-preview-item"
                    data-outcome={result.outcome}
                  >
                    <div className="board-preview-heading">
                      <Badge tone={resultOutcomeTone(result.outcome)}>
                        {resultOutcomeLabel(result.outcome)}
                      </Badge>
                      <time dateTime={result.created_at}>
                        {boardWorkerTime(result.created_at)}
                      </time>
                    </div>
                    <p>{result.summary ?? ui.boardResultNoSummary}</p>
                    <div className="board-preview-attribution">
                      {resultAttribution(result).map((label) => (
                        <span key={label}>{label}</span>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="board-preview-note">{ui.boardResultTextsEmpty}</p>
            )}
            <ResultsPageFooter query={query} />
          </>
        );
      }}
    </ResultsContent>
  );
}

function resultOwnerLabel(result: BoardCardResult): string {
  return (
    [...resultAttribution(result), boardWorkerTime(result.created_at)]
      .filter(Boolean)
      .join(" · ") || ui.boardResultReference(result.id)
  );
}

function OutputPreviewList({
  query,
  openspecHref,
}: {
  query: ResultsQuery;
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  return (
    <ResultsContent query={query}>
      {() => {
        const outputs = loadedResults(query).flatMap((result) =>
          (result.output_artifacts ?? []).map((artifact) => ({
            artifact,
            owner: resultOwnerLabel(result),
          })),
        );
        return (
          <>
            {outputs.length ? (
              <ul className="board-preview-list">
                {outputs.map(({ artifact, owner }) => (
                  <li key={artifact.id} className="board-preview-item">
                    <span className="board-preview-owner">{owner}</span>
                    <BoardArtifactGroups
                      artifacts={[artifact]}
                      openspecHref={openspecHref}
                    />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="board-preview-note">{ui.boardResultOutputsEmpty}</p>
            )}
            <ResultsPageFooter query={query} />
          </>
        );
      }}
    </ResultsContent>
  );
}

function BoardResultItem({
  id,
  api,
  workspaceId,
  projectId,
  result,
  relations,
  cardHref,
  sessionHref,
  openspecHref,
}: {
  id: string;
  api: ReturnType<typeof createApi>;
  workspaceId: string;
  projectId: string;
  result: BoardCardResult;
  relations: BoardCard["relations"];
  cardHref: (id: string) => string;
  sessionHref: (id: string) => string;
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  const initiator = result.worker && boardWorkerInitiator(result.worker);
  return (
    <li
      id={id}
      className="board-result-item"
      data-outcome={result.outcome}
      tabIndex={-1}
    >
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
      <BoardResultArtifacts
        artifacts={result.output_artifacts}
        openspecHref={openspecHref}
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
  workspaceId,
  projectId,
  relations,
  cardHref,
  sessionHref,
  openspecHref,
  query,
  historyId,
  focusId,
  onFocusHandled,
}: {
  api: ReturnType<typeof createApi>;
  workspaceId: string;
  projectId: string;
  relations: BoardCard["relations"];
  cardHref: (id: string) => string;
  sessionHref: (id: string) => string;
  openspecHref?: (selection: OpenSpecSelection) => string;
  query: ResultsQuery;
  historyId: string;
  focusId: string | null;
  onFocusHandled: () => void;
}) {
  const items = loadedResults(query);
  const target = focusId
    ? items.find((item) => item.id === focusId)
    : undefined;
  const {
    data,
    fetchNextPage,
    hasNextPage,
    isError,
    isFetching,
    isFetchingNextPage,
    refetch,
  } = query;
  // A sheet may point at a result on a page that has not been read yet.
  useEffect(() => {
    if (!focusId || target || isError) return;
    if (data && hasNextPage && !isFetching && !isFetchingNextPage)
      void fetchNextPage();
  }, [
    data,
    fetchNextPage,
    focusId,
    hasNextPage,
    isError,
    isFetching,
    isFetchingNextPage,
    target,
  ]);
  // Focus only the identified entry, never a neighbour that happens to be
  // first after a refresh.
  useEffect(() => {
    if (!target) return;
    const element = document.getElementById(`${historyId}-result-${target.id}`);
    if (!element) return;
    element.scrollIntoView?.({ block: "nearest" });
    element.focus({ preventScroll: true });
    onFocusHandled();
  }, [historyId, onFocusHandled, target]);
  const settled = !!data && !isFetching && !isFetchingNextPage;
  return (
    <ResultsContent query={query}>
      {() => (
        <>
          {focusId && !target && settled && !hasNextPage && (
            <ProblemNotice
              message={ui.boardResultStale}
              onRetry={() => void refetch()}
            />
          )}
          {items.length ? (
            <ul className="board-result-list">
              {items.map((result) => (
                <BoardResultItem
                  key={result.id}
                  id={`${historyId}-result-${result.id}`}
                  api={api}
                  workspaceId={workspaceId}
                  projectId={projectId}
                  result={result}
                  relations={relations}
                  cardHref={cardHref}
                  sessionHref={sessionHref}
                  openspecHref={openspecHref}
                />
              ))}
            </ul>
          ) : (
            <p>{ui.boardNoResults}</p>
          )}
          {hasNextPage && (
            <Button
              disabled={isFetchingNextPage}
              onClick={() => void fetchNextPage()}
            >
              {isFetchingNextPage
                ? ui.boardResultsLoadingMore
                : ui.boardResultsMore}
            </Button>
          )}
        </>
      )}
    </ResultsContent>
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
  openspecHref,
}: {
  api: ReturnType<typeof createApi>;
  baseUrl: string;
  workspaceId: string;
  projectId: string;
  card: Pick<
    BoardCard,
    | "id"
    | "result_count"
    | "relations"
    | "recent_results"
    | "output_artifact_count"
    | "recent_output_artifacts"
  >;
  cardHref?: (id: string) => string;
  sessionHref?: (id: string) => string;
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  const [historyOpen, setHistoryOpen] = useState(false);
  const [textsOpen, setTextsOpen] = useState(false);
  const [outputsOpen, setOutputsOpen] = useState(false);
  const [focusId, setFocusId] = useState<string | null>(null);
  const labelRef = useRef<HTMLButtonElement>(null);
  const historyRef = useRef<HTMLDivElement>(null);
  const historyId = useId();
  const textsId = useId();
  const outputsId = useId();
  const results = card.recent_results;
  const outputs = card.recent_output_artifacts;
  const count = card.result_count ?? results?.length ?? 0;
  const outputCount = card.output_artifact_count;
  // One lazy cursor query serves the text list, the output list and the full
  // timeline. Nothing is requested until one of them is opened.
  const query = useBoardCardResults(
    api,
    baseUrl,
    workspaceId,
    projectId,
    card.id,
    historyOpen || textsOpen || outputsOpen,
    true,
  );
  const toggleHistory = () => {
    if (historyOpen) {
      if (focusId || historyRef.current?.contains(document.activeElement))
        labelRef.current?.focus();
      setFocusId(null);
    }
    setHistoryOpen(!historyOpen);
  };
  const openResult = (resultId: string) => {
    setFocusId(resultId);
    setHistoryOpen(true);
  };
  const groups: InlineCollectionGroup[] = [];
  if (results) {
    groups.push({
      key: "result-texts",
      name: ui.boardResultTextsCollection,
      items: results.map((result) => ({
        key: result.id,
        node: (
          <ResultPreviewIcon
            result={result}
            historyId={historyId}
            historyOpen={historyOpen}
            openHistory={() => openResult(result.id)}
          />
        ),
      })),
      total: count,
      expanded: textsOpen,
      controls: textsId,
      toggle: () => setTextsOpen((value) => !value),
    });
  }
  if (outputs) {
    groups.push({
      key: "result-outputs",
      name: ui.boardResultOutputsCollection,
      items: outputs.map((output) => ({
        key: output.artifact.id,
        node: <OutputPreviewIcon output={output} openspecHref={openspecHref} />,
      })),
      total: outputCount ?? outputs.length,
      expanded: outputsOpen,
      controls: outputsId,
      toggle: () => setOutputsOpen((value) => !value),
    });
  }
  return (
    <section className="board-results" aria-label={ui.boardResults}>
      <InlineCollectionRow
        labelRef={labelRef}
        label={ui.boardResults}
        labelTitle={ui.boardResultsCount(count)}
        labelExpanded={historyOpen}
        labelControls={historyId}
        onLabelToggle={toggleHistory}
        groups={groups}
      />
      {results && (
        <section
          id={textsId}
          className="board-collection-list"
          aria-label={ui.boardResultTexts}
          hidden={historyOpen || !textsOpen}
        >
          {textsOpen && !historyOpen && <ResultTextList query={query} />}
        </section>
      )}
      {outputs && (
        <section
          id={outputsId}
          className="board-collection-list"
          aria-label={ui.boardResultOutputs}
          hidden={historyOpen || !outputsOpen}
        >
          {outputsOpen && !historyOpen && (
            <OutputPreviewList query={query} openspecHref={openspecHref} />
          )}
        </section>
      )}
      <div id={historyId} ref={historyRef} hidden={!historyOpen}>
        {historyOpen && (
          <BoardResultsList
            api={api}
            workspaceId={workspaceId}
            projectId={projectId}
            relations={card.relations}
            cardHref={cardHref}
            sessionHref={sessionHref}
            openspecHref={openspecHref}
            query={query}
            historyId={historyId}
            focusId={focusId}
            onFocusHandled={() => setFocusId(null)}
          />
        )}
      </div>
    </section>
  );
}
