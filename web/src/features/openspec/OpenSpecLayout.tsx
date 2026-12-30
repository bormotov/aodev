import { type CSSProperties, type ReactNode, useRef, useState } from "react";
import { text as ui } from "../../strings";

export const OPENSPEC_NAV_WIDTH_KEY = "aodev.openspecNavWidth";
export const MIN_OPENSPEC_NAV_WIDTH = 160;
export const MAX_OPENSPEC_NAV_WIDTH = 420;
const DEFAULT_OPENSPEC_NAV_WIDTH = 260;

function storedWidth(): number | null {
  try {
    const raw = window.localStorage.getItem(OPENSPEC_NAV_WIDTH_KEY);
    const value = raw === null ? Number.NaN : Number(raw);
    return Number.isFinite(value) &&
      value >= MIN_OPENSPEC_NAV_WIDTH &&
      value <= MAX_OPENSPEC_NAV_WIDTH
      ? value
      : null;
  } catch {
    return null;
  }
}

function persistWidth(value: number | null) {
  try {
    if (value === null) window.localStorage.removeItem(OPENSPEC_NAV_WIDTH_KEY);
    else
      window.localStorage.setItem(
        OPENSPEC_NAV_WIDTH_KEY,
        String(Math.round(value)),
      );
  } catch {
    // Storage may be unavailable; the width still applies for this session.
  }
}

/**
 * Resizable list-and-detail layout for the project OpenSpec navigator.
 * Matches the shared list-detail semantics: content-driven initial width,
 * keyboard separator, Home/double-click reset, remembered width and narrow
 * stacking through CSS.
 */
export function OpenSpecLayout({
  list,
  children,
}: {
  list: ReactNode;
  children: ReactNode;
}) {
  const [width, setWidth] = useState<number | null>(() => storedWidth());
  const layoutRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<number | null>(null);

  const pane = () =>
    layoutRef.current?.querySelector<HTMLElement>(".openspec-nav-pane");

  const clamp = (value: number) => {
    const layoutWidth = layoutRef.current?.clientWidth ?? 0;
    const max =
      layoutWidth > 0
        ? Math.min(layoutWidth / 2, MAX_OPENSPEC_NAV_WIDTH)
        : MAX_OPENSPEC_NAV_WIDTH;
    return Math.min(
      Math.max(value, MIN_OPENSPEC_NAV_WIDTH),
      Math.max(max, MIN_OPENSPEC_NAV_WIDTH),
    );
  };

  const commit = (value: number | null) => {
    setWidth(value);
    persistWidth(value);
  };

  const style =
    width === null
      ? undefined
      : ({
          "--openspec-nav-width": `${Math.round(width)}px`,
        } as CSSProperties);

  return (
    <div className="openspec-layout" ref={layoutRef} style={style}>
      {list}
      <hr
        className="openspec-nav-resizer"
        aria-orientation="vertical"
        aria-label={ui.resizeOpenSpecList}
        title={ui.resizeOpenSpecList}
        aria-valuemin={MIN_OPENSPEC_NAV_WIDTH}
        aria-valuemax={MAX_OPENSPEC_NAV_WIDTH}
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
          const current =
            width ?? (pane()?.offsetWidth || DEFAULT_OPENSPEC_NAV_WIDTH);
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
