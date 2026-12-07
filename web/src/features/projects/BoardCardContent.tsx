import { useState } from "react";
import type { components } from "../../api/schema";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";

type Card = components["schemas"]["ProjectBoardCard"];
export type CardAction =
  components["schemas"]["ProjectBoardTransition"]["action"];
type Board = components["schemas"]["ProjectBoard"];

const actionLabel = { take: ui.takeBoardCard, finish: ui.finishBoardCard };

export function BoardCardContent({
  href,
  card,
  board,
  pending,
  move,
}: {
  href: string;
  card: Card;
  board: Board;
  pending: boolean;
  move: (cardId: string, action: CardAction) => void;
}) {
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
      <div className="project-actions">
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
      </div>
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
