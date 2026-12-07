import type { ReactNode } from "react";

/** Maximum rendered nesting before the tree stops expanding containers. */
const MAX_DEPTH = 32;

function isContainer(
  value: unknown,
): value is Record<string, unknown> | unknown[] {
  return typeof value === "object" && value !== null;
}

function scalarText(value: unknown): string {
  if (value === null) return "null";
  if (typeof value === "string") return JSON.stringify(value);
  if (typeof value === "undefined") return "undefined";
  return String(value);
}

function scalarClass(value: unknown): string {
  if (value === null || value === undefined) return "tree-null";
  return `tree-${typeof value}`;
}

function containerShape(value: Record<string, unknown> | unknown[]): string {
  return Array.isArray(value)
    ? `[${value.length}]`
    : `{${Object.keys(value).length}}`;
}

function entriesOf(
  value: Record<string, unknown> | unknown[],
): Array<[string, unknown]> {
  return Array.isArray(value)
    ? value.map((item, index) => [`${index}`, item])
    : Object.entries(value);
}

function TreeLeaf({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="tree-leaf">
      {label && <span className="tree-key">{label}</span>}
      <span className={scalarClass(value)}>{scalarText(value)}</span>
    </div>
  );
}

function TreeBranch({
  label,
  value,
  depth,
  ancestors,
  open,
}: {
  label: string;
  value: Record<string, unknown> | unknown[];
  depth: number;
  ancestors: ReadonlySet<object>;
  open: boolean;
}) {
  const entries = entriesOf(value);
  if (entries.length === 0) {
    return (
      <div className="tree-leaf">
        {label && <span className="tree-key">{label}</span>}
        <span className="tree-shape">{Array.isArray(value) ? "[]" : "{}"}</span>
      </div>
    );
  }
  if (depth >= MAX_DEPTH || ancestors.has(value)) {
    return (
      <div className="tree-leaf">
        {label && <span className="tree-key">{label}</span>}
        <span className="tree-ellipsis">
          {depth >= MAX_DEPTH ? "[max depth]" : "[circular]"}
        </span>
      </div>
    );
  }
  const nextAncestors = new Set(ancestors);
  nextAncestors.add(value);
  return (
    <details className="tree-node" open={open}>
      <summary>
        {label && <span className="tree-key">{label}</span>}
        <span className="tree-shape">{containerShape(value)}</span>
      </summary>
      <div className="tree-children">
        {entries.map(([key, item]) => (
          <TreeValue
            key={`${label}.${key}`}
            label={key}
            value={item}
            depth={depth + 1}
            ancestors={nextAncestors}
            open={false}
          />
        ))}
      </div>
    </details>
  );
}

function TreeValue({
  label,
  value,
  depth,
  ancestors,
  open,
}: {
  label: string;
  value: unknown;
  depth: number;
  ancestors: ReadonlySet<object>;
  open: boolean;
}): ReactNode {
  if (isContainer(value)) {
    return (
      <TreeBranch
        label={label}
        value={value}
        depth={depth}
        ancestors={ancestors}
        open={open}
      />
    );
  }
  return <TreeLeaf label={label} value={value} />;
}

/** Interactive tree for detected JSON and YAML values. */
export function StructuredTree({ value }: { value: unknown }) {
  return (
    <div className="structured-tree">
      <TreeValue label="" value={value} depth={0} ancestors={new Set()} open />
    </div>
  );
}
