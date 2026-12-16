import { type CSSProperties, type ReactNode, useRef, useState } from "react";
import { text as ui } from "../../strings";

const DEFAULT_WIDTH_STORAGE_KEY = "aodev.backendListWidth";
const MIN_WIDTH_PX = 120;
const MAX_WIDTH_PX = 448;

export function CatalogListItem({
  href,
  selected,
  onSelect,
  children,
}: {
  href: string;
  selected: boolean;
  onSelect: () => void;
  children: ReactNode;
}) {
  return (
    <li className="backend-list-item">
      <a
        className="backend-list-link"
        href={href}
        aria-current={selected ? "true" : undefined}
        onClick={(event) => {
          if (
            event.button !== 0 ||
            event.metaKey ||
            event.ctrlKey ||
            event.shiftKey ||
            event.altKey
          )
            return;
          event.preventDefault();
          onSelect();
        }}
      >
        <strong>{children}</strong>
      </a>
    </li>
  );
}

function storedWidth(storageKey: string): number | null {
  try {
    const raw = window.localStorage.getItem(storageKey);
    const value = raw === null ? Number.NaN : Number(raw);
    return Number.isFinite(value) &&
      value >= MIN_WIDTH_PX &&
      value <= MAX_WIDTH_PX
      ? value
      : null;
  } catch {
    return null;
  }
}

function persistWidth(storageKey: string, value: number | null) {
  try {
    if (value === null) window.localStorage.removeItem(storageKey);
    else window.localStorage.setItem(storageKey, String(Math.round(value)));
  } catch {
    // Storage may be unavailable; the width still applies for this session.
  }
}

/**
 * Two-pane layout for a catalog tab: the list pane sizes itself to its content
 * by default and a separator lets the user drag or keyboard-adjust the split.
 * The choice is remembered per browser under `storageKey`; Home or a
 * double-click restores the content-driven width.
 */
export function BackendsLayout({
  list,
  children,
  storageKey = DEFAULT_WIDTH_STORAGE_KEY,
  resizeLabel = ui.resizeBackendList,
}: {
  list: ReactNode;
  children: ReactNode;
  storageKey?: string;
  resizeLabel?: string;
}) {
  const [width, setWidth] = useState<number | null>(() =>
    storedWidth(storageKey),
  );
  const layoutRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<number | null>(null);

  const pane = () =>
    layoutRef.current?.querySelector<HTMLElement>(".backend-list-pane");

  const clamp = (value: number) => {
    const layoutWidth = layoutRef.current?.clientWidth ?? 0;
    const max =
      layoutWidth > 0 ? Math.min(layoutWidth / 2, MAX_WIDTH_PX) : MAX_WIDTH_PX;
    return Math.min(Math.max(value, MIN_WIDTH_PX), Math.max(max, MIN_WIDTH_PX));
  };

  const commit = (value: number | null) => {
    setWidth(value);
    persistWidth(storageKey, value);
  };

  const style =
    width === null
      ? undefined
      : ({ "--backend-list-width": `${Math.round(width)}px` } as CSSProperties);

  return (
    <div className="backends-layout" ref={layoutRef} style={style}>
      {list}
      <hr
        className="backend-list-resizer"
        aria-orientation="vertical"
        aria-label={resizeLabel}
        title={resizeLabel}
        aria-valuemin={MIN_WIDTH_PX}
        aria-valuemax={MAX_WIDTH_PX}
        aria-valuenow={width === null ? undefined : Math.round(width)}
        tabIndex={0}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.preventDefault();
          dragRef.current = event.pointerId;
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          if (dragRef.current !== event.pointerId) return;
          const left = pane()?.getBoundingClientRect().left ?? 0;
          setWidth(clamp(event.clientX - left));
        }}
        onPointerUp={(event) => {
          if (dragRef.current !== event.pointerId) return;
          dragRef.current = null;
          event.currentTarget.releasePointerCapture(event.pointerId);
          const left = pane()?.getBoundingClientRect().left ?? 0;
          commit(clamp(event.clientX - left));
        }}
        onPointerCancel={() => {
          dragRef.current = null;
        }}
        onDoubleClick={() => commit(null)}
        onKeyDown={(event) => {
          const step = event.shiftKey ? 64 : 16;
          const current = width ?? pane()?.offsetWidth ?? 0;
          if (event.key === "ArrowLeft") {
            event.preventDefault();
            commit(clamp(current - step));
          } else if (event.key === "ArrowRight") {
            event.preventDefault();
            commit(clamp(current + step));
          } else if (event.key === "Home") {
            event.preventDefault();
            commit(null);
          }
        }}
      />
      {children}
    </div>
  );
}
