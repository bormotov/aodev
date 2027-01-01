import { Fragment, type ReactNode, type Ref } from "react";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { IconButton } from "../../components/ui";
import { text as ui } from "../../strings";

export interface InlineCollectionItem {
  key: string;
  node: ReactNode;
}

export interface InlineCollectionGroup {
  key: string;
  /** Lower-case collection name used in the overflow hint. */
  name: string;
  /** Rendered controls, at most the preview limit. */
  items: readonly InlineCollectionItem[];
  /** Total entries, including the ones that are only reachable after expanding. */
  total: number;
  expanded: boolean;
  controls: string;
  toggle: () => void;
}

/**
 * Shared label and independent preview groups for inline collections.
 *
 * The label toggles the collection's primary view. Every group keeps its own
 * single + immediately after its icons, and the + only toggles that group.
 */
export function InlineCollectionRow({
  label,
  labelTitle,
  labelRef,
  labelExpanded,
  labelControls,
  onLabelToggle,
  groups,
}: {
  label: ReactNode;
  labelTitle?: string;
  labelRef?: Ref<HTMLButtonElement>;
  labelExpanded?: boolean;
  labelControls?: string;
  onLabelToggle?: () => void;
  groups: readonly InlineCollectionGroup[];
}) {
  return (
    <div className="board-collection-row">
      <button
        ref={labelRef}
        type="button"
        className="board-collection-label"
        title={labelTitle}
        aria-expanded={labelExpanded}
        aria-controls={labelControls}
        onClick={onLabelToggle}
      >
        {label}
      </button>
      <div className="board-collection-groups">
        {groups.map((group) => {
          const shown = group.items.slice(0, 3);
          const hidden = Math.max(0, group.total - shown.length);
          if (!shown.length && hidden === 0) return null;
          return (
            <div className="board-collection-group" key={group.key}>
              {shown.map((item) => (
                <Fragment key={item.key}>{item.node}</Fragment>
              ))}
              {hidden > 0 && (
                <IconButton
                  className="board-collection-overflow"
                  label={ui.boardCollectionOverflow(group.name, hidden)}
                  aria-controls={group.controls}
                  aria-expanded={group.expanded}
                  onClick={group.toggle}
                >
                  <MaterialSymbol name="add" />
                </IconButton>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
