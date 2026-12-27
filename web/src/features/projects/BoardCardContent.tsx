import type { ReactNode } from "react";
import { useState } from "react";
import type { components } from "../../api/schema";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";

type Card = components["schemas"]["ProjectBoardCard"];
export type CardAction =
  components["schemas"]["ProjectBoardTransition"]["action"];
type Board = components["schemas"]["ProjectBoard"];
type History = components["schemas"]["ProjectBoardCardRunHistory"]["items"];
type TaskType = components["schemas"]["ProjectBoardTaskType"];

const actionLabel = { take: ui.takeBoardCard, finish: ui.finishBoardCard };

export function BoardCardContent({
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
  runForm,
  renderResult,
}: {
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
  onRun?: () => void;
  sessionHref?: (id: string) => string;
  runForm?: ReactNode;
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
      {card.taker && (
        <p className="board-card-taker">
          {ui.boardCardTaker(card.taker.kind, card.taker.id)}
        </p>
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
          <Button
            key={action}
            size="sm"
            disabled={pending}
            onClick={() => move(card.id, action)}
          >
            {actionLabel[action]}
          </Button>
        ))}
        <CopyCardLink href={href} title={card.title} />
        {runEnabled && (
          <Button
            size="sm"
            variant="primary"
            disabled={pending || !knownType || !card.description?.trim()}
            onClick={onRun}
          >
            {ui.boardRun}
          </Button>
        )}
      </div>
      {runEnabled && runs.length > 0 && (
        <section aria-label={ui.boardRunHistory}>
          <h3>{ui.boardRunHistory}</h3>
          <ul>
            {runs.map((run) => (
              <li key={run.launch_id}>
                {run.available && sessionHref ? (
                  <a href={sessionHref(run.session_id)}>
                    {ui.boardTaskType(run.task_type)} ·{" "}
                    {new Date(run.created_at).toLocaleString()}
                  </a>
                ) : (
                  <span>
                    {ui.boardTaskType(run.task_type)} · {ui.boardRunUnavailable}
                  </span>
                )}
                {run.scenario_status && (
                  <> · {ui.boardTaskType(run.scenario_status)}</>
                )}
                {run.result_id && renderResult?.(run.result_id, run.task_type)}
              </li>
            ))}
          </ul>
        </section>
      )}
      {runForm}
    </>
  );
}

function CopyCardLink({ href, title }: { href: string; title: string }) {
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
  return (
    <>
      <Button
        size="sm"
        variant="ghost"
        aria-label={ui.copyNamedBoardCardLink(title)}
        onClick={() => void copy()}
      >
        {ui.copyBoardCardLink}
      </Button>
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
}
