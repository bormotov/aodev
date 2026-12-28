import type { ReactNode } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { routeHref } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import type { BoardCard, BoardTaskType } from "./boardPresentation";
import { ScenarioResultDisclosure } from "./ScenarioResult";
import { boardAccessError, useBoardRuns } from "./useProjectBoard";

type Run = components["schemas"]["ProjectBoardCardRunHistory"]["items"][number];
type SessionLink = components["schemas"]["ProjectBoardSessionSummary"];

const sessionHref = (sessionId: string) =>
  routeHref({ name: "session", sessionId });

function launchTime(value: string): string {
  return new Date(value).toLocaleString();
}

function sessionActivity(item: SessionLink | Run): string | undefined {
  if (!item.available) return undefined;
  if (item.waiting_for_user) return ui.waitingForUserLabel;
  if (item.active_turn_id) return ui.running;
  return undefined;
}

export function BoardSessionPreview({
  card,
  expanded,
  controls,
  toggle,
}: {
  card: BoardCard;
  expanded: boolean;
  controls: string;
  toggle: () => void;
}) {
  const previews = card.recent_sessions?.slice(0, 3) ?? [];
  const overflow = Math.max(0, (card.session_count ?? 0) - previews.length);
  if (!previews.length && !overflow) return null;
  return (
    <>
      {previews.map((link) => {
        const activity = sessionActivity(link);
        const hint = [
          link.available ? link.title || ui.untitled : ui.boardRunUnavailable,
          launchTime(link.created_at),
          activity,
        ]
          .filter(Boolean)
          .join(" · ");
        return link.available ? (
          <a
            key={link.session_id}
            className="icon-btn board-session-preview"
            href={sessionHref(link.session_id)}
            title={hint}
            aria-label={hint}
          >
            <MaterialSymbol name="description" />
            {activity && (
              <span
                aria-hidden="true"
                className={
                  link.waiting_for_user ? "board-waiting-marker" : "running"
                }
              />
            )}
          </a>
        ) : (
          <IconButton
            className="board-session-preview"
            key={link.session_id}
            label={hint}
            variant="secondary"
            disabled
          >
            <MaterialSymbol name="description" />
          </IconButton>
        );
      })}
      {overflow > 0 && (
        <Button
          size="sm"
          aria-label={ui.boardSessionOverflow(overflow)}
          aria-controls={controls}
          aria-expanded={expanded}
          onClick={toggle}
        >
          +{overflow}
        </Button>
      )}
    </>
  );
}

export function BoardRunHistoryList({
  runs,
  href = sessionHref,
  renderResult,
}: {
  runs: readonly Run[];
  href?: (id: string) => string;
  renderResult?: (id: string, type: BoardTaskType) => ReactNode;
}) {
  return (
    <ul className="board-run-history">
      {runs.map((run) => {
        const label = run.available
          ? run.title || ui.boardTaskType(run.task_type)
          : ui.boardRunUnavailable;
        const activity = sessionActivity(run);
        const time = launchTime(run.created_at);
        return (
          <li key={run.launch_id}>
            {run.available ? (
              <a href={href(run.session_id)} title={`${label} · ${time}`}>
                {label} · {time}
              </a>
            ) : (
              <span>
                {label} · {time}
              </span>
            )}
            {activity && (
              <span
                className={run.waiting_for_user ? "waiting-label" : undefined}
              >
                {" "}
                · {activity}
              </span>
            )}
            {run.scenario_status && (
              <> · {ui.boardTaskType(run.scenario_status)}</>
            )}
            {run.result_id && renderResult?.(run.result_id, run.task_type)}
          </li>
        );
      })}
    </ul>
  );
}

export function BoardScenarioResult({
  api,
  workspaceId,
  projectId,
  resultId,
  type,
}: {
  api: ReturnType<typeof createApi>;
  workspaceId: string;
  projectId: string;
  resultId: string;
  type: BoardTaskType;
}) {
  const kind = type === "review" || type === "debate" ? type : "ideas";
  return (
    <ScenarioResultDisclosure
      api={api}
      workspaceId={workspaceId}
      projectId={projectId}
      resultId={resultId}
      kindHint={kind}
      summary={
        kind === "review"
          ? ui.reviewResult
          : kind === "debate"
            ? ui.debateResult
            : ui.ideasResult
      }
    />
  );
}

export function ExpandedBoardRuns({
  api,
  baseUrl,
  workspaceId,
  projectId,
  cardId,
  results,
}: {
  api: ReturnType<typeof createApi>;
  baseUrl: string;
  workspaceId: string;
  projectId: string;
  cardId: string;
  results: boolean;
}) {
  const query = useBoardRuns(
    api,
    baseUrl,
    workspaceId,
    projectId,
    cardId,
    true,
    true,
  );
  if (boardAccessError(query.error))
    return <ProblemNotice message={ui.boardHistoryLoadError} />;
  if (query.isError)
    return (
      <ProblemNotice
        message={ui.boardHistoryLoadError}
        onRetry={() => void query.refetch()}
      />
    );
  if (!query.isFetchedAfterMount || !query.data)
    return <output>{ui.boardHistoryLoading}</output>;
  if (!query.data.items.length) return <p>{ui.boardNoRuns}</p>;
  return (
    <BoardRunHistoryList
      runs={query.data.items}
      renderResult={
        results
          ? (resultId, type) => (
              <BoardScenarioResult
                api={api}
                workspaceId={workspaceId}
                projectId={projectId}
                resultId={resultId}
                type={type}
              />
            )
          : undefined
      }
    />
  );
}
