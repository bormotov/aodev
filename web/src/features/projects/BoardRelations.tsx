import { useId, useState } from "react";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { Badge } from "../../components/ui";
import { text as ui } from "../../strings";
import {
  type BoardCard,
  type BoardRelation,
  type BoardSnapshot,
  boardBlockers,
  boardRelationGroups,
  boardRelationLabel,
} from "./boardPresentation";

function ColumnLabel({
  columns,
  columnId,
}: {
  columns: BoardSnapshot["columns"];
  columnId: string;
}) {
  const column = columns.find((item) => item.id === columnId);
  return (
    <span className="board-link-column">
      {column ? ui.boardLinkColumn(column.label) : columnId}
    </span>
  );
}

/** Always-visible lock and links to every unfinished direct prerequisite. */
export function BoardBlockerStrip({
  card,
  cardHref,
}: {
  card: Pick<BoardCard, "blockers">;
  cardHref: (id: string) => string;
}) {
  const blockers = boardBlockers(card);
  if (!blockers.length) return null;
  return (
    <p className="board-blockers" role="note">
      <MaterialSymbol name="lock" size={16} />
      <span className="board-blockers-label">{ui.boardBlockedBy}:</span>{" "}
      {blockers.map((blocker, index) => (
        <span className="board-blocker" key={blocker.id}>
          {index > 0 && ", "}
          <a href={cardHref(blocker.id)}>{blocker.title}</a>
        </span>
      ))}
    </p>
  );
}

function RelationItem({
  link,
  columns,
  cardHref,
}: {
  link: BoardRelation;
  columns: BoardSnapshot["columns"];
  cardHref: (id: string) => string;
}) {
  return (
    <li className="board-link-item">
      <a className="board-link-peer" href={cardHref(link.peer.id)}>
        {link.peer.title}
      </a>
      <ColumnLabel columns={columns} columnId={link.peer.column_id} />
      <span className="board-link-reason">{link.reason}</span>
      {link.source_result_id && (
        <Badge tone="info">{ui.boardLinkSourceResult}</Badge>
      )}
      {link.source_worker_id && (
        <Badge tone="info">{ui.boardLinkSourceWorker}</Badge>
      )}
    </li>
  );
}

/** Expandable direct links grouped by their direction on this card. */
export function BoardLinksSection({
  card,
  columns,
  cardHref,
}: {
  card: Pick<BoardCard, "relations">;
  columns: BoardSnapshot["columns"];
  cardHref: (id: string) => string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const relations = card.relations ?? [];
  if (!relations.length) return null;
  const groups = boardRelationGroups(relations);
  return (
    <section className="board-links" aria-label={ui.boardLinks}>
      <button
        type="button"
        className="chip board-links-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((value) => !value)}
      >
        <MaterialSymbol name="description" size={16} />
        <span>{ui.boardLinksCount(relations.length)}</span>
      </button>
      <div id={id} hidden={!open}>
        {open &&
          groups.map(([direction, items]) => (
            <section
              className="board-link-group"
              key={direction}
              aria-label={boardRelationLabel(direction)}
            >
              <h4>{boardRelationLabel(direction)}</h4>
              <ul className="board-link-list">
                {items.map((link) => (
                  <RelationItem
                    key={link.id}
                    link={link}
                    columns={columns}
                    cardHref={cardHref}
                  />
                ))}
              </ul>
            </section>
          ))}
      </div>
    </section>
  );
}

/** Produced tasks attributed to one expanded result. */
export function ProducedTasks({
  card,
  resultId,
  cardHref,
}: {
  card: Pick<BoardCard, "relations">;
  resultId: string;
  cardHref: (id: string) => string;
}) {
  const produced = (card.relations ?? []).filter(
    (link) =>
      link.direction === "produced" && link.source_result_id === resultId,
  );
  if (!produced.length) return null;
  return (
    <div className="board-produced-tasks">
      <h4>{ui.boardProducedTasks}</h4>
      <ul>
        {produced.map((link) => (
          <li key={link.id}>
            <a href={cardHref(link.peer.id)}>{link.peer.title}</a>
            <span className="board-link-reason">{link.reason}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
