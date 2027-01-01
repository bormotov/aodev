import type { MouseEventHandler, ReactNode } from "react";
import { useId, useState } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { Button, IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BoardBlockerStrip, BoardLinksSection } from "./BoardRelations";
import {
  BoardRunHistoryList,
  BoardSessionPreview,
  boardSessionPreview,
  ExpandedBoardLinkedSessions,
} from "./BoardSessionLinks";
import { BoardTaker } from "./BoardTaker";
import { BoardResultsSection, BoardWorkStatus } from "./BoardWork";
import {
  boardActions,
  boardCapabilities,
  boardCardStalled,
  boardEligibleWorkers,
  boardIsBlocked,
} from "./boardPresentation";

type Card = components["schemas"]["ProjectBoardCard"];
export type CardAction =
  components["schemas"]["ProjectBoardTransition"]["action"];
type Board = components["schemas"]["ProjectBoard"];
type History = components["schemas"]["ProjectBoardCardRunHistory"]["items"];
type TaskType = components["schemas"]["ProjectBoardTaskType"];

export function BoardCardContent({
  api,
  connection,
  href,
  card,
  board,
  workspaceId,
  pending,
  move,
  cardHref,
  runEnabled = false,
  ideasEnabled = false,
  reviewEnabled = false,
  debateEnabled = false,
  runs = [],
  takeIntoChat,
  onFinish,
  onTypeChange,
  onRun,
  sessionHref,
  renderResult,
}: {
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  href: string;
  card: Card;
  board: Board;
  workspaceId: string;
  pending: boolean;
  cardHref: (id: string) => string;
  ideasEnabled?: boolean;
  reviewEnabled?: boolean;
  debateEnabled?: boolean;
  move: (cardId: string, action: CardAction) => void;
  onFinish?: (card: Card, opener: HTMLButtonElement) => void;
  runEnabled?: boolean;
  runs?: History;
  takeIntoChat?: {
    pending: boolean;
    onTake: () => void;
  };
  onTypeChange?: (
    taskType: components["schemas"]["ProjectBoardTaskType"],
  ) => void;
  onRun?: MouseEventHandler<HTMLButtonElement>;
  sessionHref?: (id: string) => string;
  renderResult?: (id: string, taskType?: TaskType) => ReactNode;
}) {
  const taskType: TaskType = card.task_type ?? "task";
  const knownType =
    ["task", "bug", "feature", "improvement"].includes(taskType) ||
    (ideasEnabled && taskType === "ideas") ||
    (reviewEnabled && taskType === "review") ||
    (debateEnabled && taskType === "debate");
  const options = boardCapabilities(connection.capabilities);
  const blocked = options.relations && boardIsBlocked(card);
  const actions = options.taskResultHistory
    ? ([
        "take",
        ...(boardEligibleWorkers(card).length ? (["finish"] as const) : []),
      ] as readonly CardAction[])
    : board.transitions
        .filter(
          ({ source_column_id, action }) =>
            source_column_id === card.column_id &&
            (action === "take" || action === "finish"),
        )
        .map(({ action }) => action);
  const linkedSessions = options.taskSessionLinks;
  const columnRole = board.columns.find(
    (column) => column.id === card.column_id,
  )?.role;
  const sessionPreview = boardSessionPreview(card, linkedSessions);
  const [sessionsOpen, setSessionsOpen] = useState(false);
  const sessionsId = useId();
  const preview =
    linkedSessions && sessionPreview.linked && sessionPreview.show;
  const expanded = sessionsOpen;
  const togglePreview = () => setSessionsOpen((value) => !value);
  return (
    <>
      {card.description && (
        <p className="board-card-description">{card.description}</p>
      )}
      {options.relations && (
        <BoardBlockerStrip card={card} cardHref={cardHref} />
      )}
      {runEnabled && (
        <label>
          {ui.boardCardType}
          <select
            aria-label={ui.boardCardType}
            value={taskType}
            disabled={pending}
            onChange={(event) => onTypeChange?.(event.target.value as TaskType)}
          >
            {!knownType && (
              <option value={taskType} disabled>
                {ui.boardTaskType(taskType)}
              </option>
            )}
            {[
              "task",
              "bug",
              "feature",
              "improvement",
              ...(ideasEnabled ? ["ideas"] : []),
              ...(reviewEnabled ? ["review"] : []),
              ...(debateEnabled ? ["debate"] : []),
            ].map((type) => (
              <option key={type} value={type}>
                {ui.boardTaskType(type)}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="board-card-actions">
        {takeIntoChat && (
          <IconButton
            className="board-take-into-chat"
            label={ui.takeIntoChat}
            variant="secondary"
            disabled={pending || takeIntoChat.pending || blocked}
            aria-busy={takeIntoChat.pending || undefined}
            title={blocked ? ui.boardTakeBlocked : undefined}
            onClick={takeIntoChat.onTake}
          >
            <MaterialSymbol name="pan_tool_alt_left" />
            {takeIntoChat.pending && (
              <span className="sr-only">{ui.takingIntoChat}</span>
            )}
          </IconButton>
        )}
        {actions.map((action) => (
          <IconButton
            key={action}
            label={boardActions[action].label}
            variant={action === "finish" ? "primary" : "secondary"}
            disabled={
              pending ||
              (action === "take" && blocked) ||
              (action === "finish" && options.taskResultHistory && !onFinish)
            }
            title={
              action === "take" && blocked ? ui.boardTakeBlocked : undefined
            }
            onClick={(event) => {
              if (action === "finish" && options.taskResultHistory) {
                onFinish?.(card, event.currentTarget);
                return;
              }
              move(card.id, action);
            }}
          >
            <MaterialSymbol name={boardActions[action].icon} />
          </IconButton>
        ))}
        <CopyCardLink href={href} title={card.title} />
        {runEnabled && onRun && (
          <IconButton
            label={ui.boardRun}
            variant="primary"
            disabled={pending || !knownType || !card.description?.trim()}
            title={
              card.description?.trim()
                ? ui.boardRun
                : ui.boardRunDescriptionRequired
            }
            onClick={onRun}
          >
            <MaterialSymbol name="play_arrow" />
          </IconButton>
        )}
      </div>
      {options.taskResultHistory && (
        <BoardWorkStatus
          workers={card.active_workers}
          stalled={boardCardStalled(card, columnRole)}
          sessionHref={sessionHref}
        />
      )}
      {options.taskResultHistory && (
        <BoardResultsSection
          api={api}
          baseUrl={connection.baseUrl}
          workspaceId={workspaceId}
          projectId={board.project_id}
          card={card}
          cardHref={cardHref}
          sessionHref={sessionHref}
        />
      )}
      {options.relations && (
        <BoardLinksSection
          card={card}
          columns={board.columns}
          cardHref={cardHref}
        />
      )}
      {preview && (
        <section className="board-card-sessions" aria-label={ui.linkedSessions}>
          <div className="board-card-session-controls">
            <BoardSessionPreview
              previews={sessionPreview.previews}
              count={sessionPreview.count}
              linked
              expanded={expanded}
              controls={sessionsId}
              toggle={togglePreview}
            />
            {sessionPreview.overflow === 0 && (
              <Button
                size="sm"
                aria-controls={sessionsId}
                aria-expanded={expanded}
                aria-label={
                  expanded ? ui.hideLinkedSessions : ui.linkedSessions
                }
                onClick={togglePreview}
              >
                {expanded ? ui.hideLinkedSessions : ui.linkedSessions}
              </Button>
            )}
          </div>
          <div id={sessionsId} hidden={!expanded}>
            {expanded && (
              <ExpandedBoardLinkedSessions
                api={api}
                baseUrl={connection.baseUrl}
                workspaceId={workspaceId}
                projectId={board.project_id}
                cardId={card.id}
                href={sessionHref}
              />
            )}
          </div>
        </section>
      )}
      {runEnabled && runs.length > 0 && (
        <section aria-label={ui.boardRunHistory}>
          <h3>{ui.boardRunHistory}</h3>
          <BoardRunHistoryList
            runs={runs}
            href={sessionHref}
            renderResult={renderResult}
          />
        </section>
      )}
      {card.taker && (
        <BoardTaker
          api={api}
          connection={connection}
          taker={card.taker}
          historical={options.taskResultHistory}
        />
      )}
    </>
  );
}

export function useBoardCardLink(href: string) {
  const [copied, setCopied] = useState(false);
  const [manual, setManual] = useState("");
  async function copy() {
    const url = new URL(window.location.href);
    url.search = "";
    url.hash = href;
    if (navigator.clipboard) {
      try {
        await navigator.clipboard.writeText(url.href);
        setManual("");
        setCopied(true);
        return;
      } catch {
        // The link remains selectable when clipboard access is unavailable.
      }
    }
    setCopied(false);
    setManual(url.href);
  }
  const feedback = (
    <>
      {copied && (
        <output className="board-link-copied">{ui.boardCardLinkCopied}</output>
      )}
      {manual && (
        <label className="board-manual-link">
          {ui.boardCardLink}
          <input
            value={manual}
            readOnly
            onFocus={(event) => event.currentTarget.select()}
          />
        </label>
      )}
    </>
  );
  return { copy, feedback };
}

function CopyCardLink({ href, title }: { href: string; title: string }) {
  const { copy, feedback } = useBoardCardLink(href);
  return (
    <>
      <IconButton
        label={ui.copyNamedBoardCardLink(title)}
        variant="secondary"
        onClick={() => void copy()}
      >
        <MaterialSymbol name="content_copy" />
      </IconButton>
      {feedback}
    </>
  );
}
