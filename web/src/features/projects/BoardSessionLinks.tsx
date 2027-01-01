import type { ReactNode } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { routeHref } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import type { BoardCard, BoardTaskType } from "./boardPresentation";
import { InlineCollectionRow } from "./InlineCollection";
import { RequestedSkill } from "./RequestedSkill";
import { ScenarioResultDisclosure } from "./ScenarioResult";
import { linkedOriginLabels } from "./TaskLinks";
import {
  boardAccessError,
  useBoardCardSessions,
  useBoardRuns,
} from "./useProjectBoard";

type Run = components["schemas"]["ProjectBoardCardRunHistory"]["items"][number];
type SessionLink = components["schemas"]["ProjectBoardSessionSummary"];
type LinkedSessionSummary = components["schemas"]["LinkedSessionSummary"];
type LinkedSession = components["schemas"]["LinkedSession"];
type PreviewItem = SessionLink | LinkedSessionSummary;
export type TaskSessionOrigin =
  components["schemas"]["TaskSessionEvent"]["origin"];

const sessionHref = (sessionId: string) =>
  routeHref({ name: "session", sessionId });

function launchTime(value: string): string {
  return new Date(value).toLocaleString();
}

function sessionActivity(
  item: Pick<SessionLink, "available" | "active_turn_id" | "waiting_for_user">,
): string | undefined {
  if (!item.available) return undefined;
  if (item.waiting_for_user) return ui.waitingForUserLabel;
  if (item.active_turn_id) return ui.running;
  return undefined;
}

function previewTime(item: PreviewItem): string {
  return "latest_at" in item ? item.latest_at : item.created_at;
}

function previewOrigins(item: PreviewItem): readonly TaskSessionOrigin[] {
  return "origins" in item ? item.origins : [];
}

function sessionRank(
  item: Pick<PreviewItem, "available" | "active_turn_id" | "waiting_for_user">,
): number {
  if (!item.available) return 3;
  if (item.waiting_for_user) return 0;
  if (item.active_turn_id) return 1;
  return 2;
}

/** Stable activity priority: waiting, running, then every other session. */
export function prioritizeSessionPreviews<T extends PreviewItem>(
  items: readonly T[],
): T[] {
  return items
    .map((item, index) => ({ item, index, rank: sessionRank(item) }))
    .sort((left, right) => left.rank - right.rank || left.index - right.index)
    .map(({ item }) => item);
}

export function boardSessionPreview(
  card: Pick<
    BoardCard,
    | "linked_session_count"
    | "linked_sessions"
    | "session_count"
    | "recent_sessions"
  >,
  linkedAvailable: boolean,
) {
  const linked = linkedAvailable;
  const all: readonly PreviewItem[] = linked
    ? (card.linked_sessions ?? [])
    : (card.recent_sessions ?? []);
  const count = linked
    ? (card.linked_session_count ?? all.length)
    : (card.session_count ?? all.length);
  const previews = prioritizeSessionPreviews(all).slice(0, 3);
  return {
    linked,
    previews,
    count,
    show: previews.length > 0 || count > 0,
  };
}

export function BoardSessionPreview({
  previews,
  count,
  linked = false,
  expanded,
  controls,
  toggle,
}: {
  previews: readonly PreviewItem[];
  count: number;
  linked?: boolean;
  expanded: boolean;
  controls: string;
  toggle: () => void;
}) {
  if (!previews.length && count === 0) return null;
  const items = previews.map((link) => {
    const activity = sessionActivity(link);
    const time = launchTime(previewTime(link));
    const origins = linked ? linkedOriginLabels(previewOrigins(link)) : [];
    const hint = [
      link.available ? link.title || ui.untitled : ui.boardRunUnavailable,
      time,
      ...origins,
      activity,
    ]
      .filter(Boolean)
      .join(" · ");
    return {
      key: link.session_id,
      node: link.available ? (
        <a
          className="icon-btn board-session-preview"
          href={sessionHref(link.session_id)}
          title={hint}
          aria-label={hint}
        >
          <MaterialSymbol name="forum" />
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
          label={hint}
          variant="secondary"
          disabled
        >
          <MaterialSymbol name="forum" />
        </IconButton>
      ),
    };
  });
  return (
    <InlineCollectionRow
      label={linked ? ui.linkedSessions : ui.boardRunHistory}
      labelTitle={
        linked ? ui.linkedSessionsCount(count) : ui.boardRunHistoryCount(count)
      }
      labelExpanded={expanded}
      labelControls={controls}
      onLabelToggle={toggle}
      groups={[
        {
          key: "sessions",
          name: linked
            ? ui.linkedSessionsCollection
            : ui.boardRunHistoryCollection,
          items,
          total: count,
          expanded,
          controls,
          toggle,
        },
      ]}
    />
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
            {(run.skill_name || run.skill_ref) && (
              <div className="board-run-skill-record">
                <RequestedSkill
                  skillName={run.skill_name}
                  skillRef={run.skill_ref}
                />
              </div>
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

export function LinkedSessionItem({
  item,
  href = sessionHref,
}: {
  item: LinkedSession | LinkedSessionSummary;
  href?: (id: string) => string;
}) {
  const activity = sessionActivity(item);
  const time = launchTime(item.latest_at);
  const origins = linkedOriginLabels(item.origins);
  const label = [
    item.available ? item.title || ui.untitled : ui.boardRunUnavailable,
    time,
    ...origins,
    activity,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <li>
      <div className="board-linked-session-line">
        {item.available ? (
          <a href={href(item.session_id)} title={label} aria-label={label}>
            <MaterialSymbol name="forum" />
            <span>{item.title || ui.untitled}</span>
          </a>
        ) : (
          <span
            className="board-linked-session-unavailable"
            title={label}
            role="img"
            aria-label={label}
          >
            <MaterialSymbol name="forum" />
            <span>{ui.boardRunUnavailable}</span>
          </span>
        )}
        {activity && (
          <span className={item.waiting_for_user ? "waiting-label" : "running"}>
            {activity}
          </span>
        )}
        <time dateTime={item.latest_at}>{time}</time>
      </div>
      <div className="board-linked-origins">
        {origins.map((origin) => (
          <span key={origin}>{origin}</span>
        ))}
      </div>
    </li>
  );
}

export function ExpandedBoardLinkedSessions({
  api,
  baseUrl,
  workspaceId,
  projectId,
  cardId,
  href = sessionHref,
}: {
  api: ReturnType<typeof createApi>;
  baseUrl: string;
  workspaceId: string;
  projectId: string;
  cardId: string;
  href?: (id: string) => string;
}) {
  const query = useBoardCardSessions(
    api,
    baseUrl,
    workspaceId,
    projectId,
    cardId,
    true,
    true,
  );
  if (boardAccessError(query.error))
    return <ProblemNotice message={ui.linkedSessionsLoadError} />;
  if (query.isError)
    return (
      <ProblemNotice
        message={ui.linkedSessionsLoadError}
        onRetry={() => void query.refetch()}
      />
    );
  if (!query.isFetchedAfterMount || !query.data)
    return <output>{ui.loadingLinkedSessions}</output>;
  const items = Array.from(
    new Map(
      query.data.pages.flatMap((page) =>
        page.items.map((item) => [item.session_id, item] as const),
      ),
    ).values(),
  );
  if (!items.length) return <p>{ui.noLinkedSessions}</p>;
  return (
    <>
      <ul className="board-linked-sessions">
        {items.map((item) => (
          <LinkedSessionItem key={item.session_id} item={item} href={href} />
        ))}
      </ul>
      {query.hasNextPage && (
        <Button
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {query.isFetchingNextPage ? ui.loadingLinkedSessions : ui.loadMore}
        </Button>
      )}
    </>
  );
}
