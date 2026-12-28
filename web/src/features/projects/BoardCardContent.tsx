import type { MouseEventHandler, ReactNode } from "react";
import { useState } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BoardRunHistoryList } from "./BoardSessionLinks";
import { BoardTaker } from "./BoardTaker";
import { boardActions } from "./boardPresentation";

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
  pending,
  move,
  runEnabled = false,
  ideasEnabled = false,
  reviewEnabled = false,
  debateEnabled = false,
  runs = [],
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
  pending: boolean;
  ideasEnabled?: boolean;
  reviewEnabled?: boolean;
  debateEnabled?: boolean;
  move: (cardId: string, action: CardAction) => void;
  runEnabled?: boolean;
  runs?: History;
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
  const actions = board.transitions.filter(
    ({ source_column_id, action }) =>
      source_column_id === card.column_id &&
      (action === "take" || action === "finish"),
  );
  return (
    <>
      {card.description && (
        <p className="board-card-description">{card.description}</p>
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
        {actions.map(({ action }) => (
          <IconButton
            key={action}
            label={boardActions[action].label}
            variant="secondary"
            disabled={pending}
            onClick={() => move(card.id, action)}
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
        <BoardTaker api={api} connection={connection} taker={card.taker} />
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
