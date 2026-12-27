import { X } from "lucide-react";
import {
  type CSSProperties,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { text as ui } from "../../strings";

export const PANEL_WIDTH_KEY = "aodev.sessionPanelWidth";
export const DEFAULT_PANEL_WIDTH = 360;
export const MIN_PANEL_WIDTH = 280;
export const MAX_PANEL_WIDTH = 640;
const NARROW_QUERY = "(max-width: 64rem)";

export function clampPanelWidth(value: number): number {
  return Math.min(
    Math.max(Math.round(value), MIN_PANEL_WIDTH),
    MAX_PANEL_WIDTH,
  );
}

function readPanelWidth(): number {
  try {
    const raw = window.localStorage?.getItem(PANEL_WIDTH_KEY);
    const value = raw === null ? Number.NaN : Number(raw);
    return Number.isFinite(value)
      ? clampPanelWidth(value)
      : DEFAULT_PANEL_WIDTH;
  } catch {
    return DEFAULT_PANEL_WIDTH;
  }
}

function savePanelWidth(width: number | null): void {
  try {
    if (width === null) window.localStorage?.removeItem(PANEL_WIDTH_KEY);
    else
      window.localStorage?.setItem(PANEL_WIDTH_KEY, String(Math.round(width)));
  } catch {
    // Preferences are optional; blocked storage must not break the panel.
  }
}

function useNarrowViewport(): boolean {
  const [narrow, setNarrow] = useState(
    () => window.matchMedia?.(NARROW_QUERY).matches ?? false,
  );
  useEffect(() => {
    const media = window.matchMedia?.(NARROW_QUERY);
    if (!media) return;
    const update = () => setNarrow(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return narrow;
}

export interface PanelTab {
  id: string;
  label: string;
  content: ReactNode;
}

/**
 * The session's second pane.
 *
 * Wide screens show a resizable separator whose width is remembered on this
 * device. Narrow screens show the panel as an overlay drawer; Escape, the
 * overlay or the close control dismiss it. The caller owns the route and the
 * stored panel state, so dismissal decides whether history is replaced.
 */
export function SessionPanel({
  tabs,
  activeTab,
  onSelectTab,
  onClose,
}: {
  tabs: readonly PanelTab[];
  activeTab: string;
  onSelectTab: (id: string) => void;
  onClose: () => void;
}) {
  const narrow = useNarrowViewport();
  const [width, setWidth] = useState(readPanelWidth);
  const [resizing, setResizing] = useState(false);
  const panelRef = useRef<HTMLElement>(null);
  const drag = useRef<number | null>(null);
  const active = tabs.find((tab) => tab.id === activeTab) ?? tabs[0];

  const commitWidth = (value: number | null) => {
    const next = value === null ? DEFAULT_PANEL_WIDTH : clampPanelWidth(value);
    setWidth(next);
    savePanelWidth(value === null ? null : next);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!active) return null;

  return (
    <>
      {narrow && (
        <button
          title={ui.closeSessionPanel}
          type="button"
          className="drawer-overlay session-panel-overlay"
          aria-label={ui.closeSessionPanel}
          tabIndex={-1}
          onClick={onClose}
        />
      )}
      <aside
        ref={panelRef}
        className={`session-panel${narrow ? " session-panel-drawer" : ""}${
          resizing ? " session-panel-resizing" : ""
        }`}
        aria-label={ui.sessionPanel}
        style={{ "--session-panel-width": `${width}px` } as CSSProperties}
      >
        {!narrow && (
          <hr
            className="session-panel-resizer"
            aria-orientation="vertical"
            aria-label={ui.resizeSessionPanel}
            title={ui.resizeSessionPanel}
            aria-valuemin={MIN_PANEL_WIDTH}
            aria-valuemax={MAX_PANEL_WIDTH}
            aria-valuenow={Math.round(width)}
            tabIndex={0}
            onPointerDown={(event) => {
              if (event.button !== 0) return;
              event.preventDefault();
              drag.current = event.pointerId;
              setResizing(true);
              event.currentTarget.setPointerCapture?.(event.pointerId);
            }}
            onPointerMove={(event) => {
              if (drag.current !== event.pointerId) return;
              const right =
                panelRef.current?.getBoundingClientRect().right ??
                window.innerWidth;
              setWidth(clampPanelWidth(right - event.clientX));
            }}
            onPointerUp={(event) => {
              if (drag.current !== event.pointerId) return;
              drag.current = null;
              setResizing(false);
              event.currentTarget.releasePointerCapture?.(event.pointerId);
              const right =
                panelRef.current?.getBoundingClientRect().right ??
                window.innerWidth;
              commitWidth(right - event.clientX);
            }}
            onPointerCancel={() => {
              drag.current = null;
              setResizing(false);
            }}
            onDoubleClick={() => commitWidth(null)}
            onKeyDown={(event) => {
              const step = event.shiftKey ? 64 : 16;
              if (event.key === "ArrowLeft") {
                event.preventDefault();
                commitWidth(width + step);
              } else if (event.key === "ArrowRight") {
                event.preventDefault();
                commitWidth(width - step);
              } else if (event.key === "Home") {
                event.preventDefault();
                commitWidth(null);
              }
            }}
          />
        )}
        <div className="session-panel-inner">
          <div className="session-panel-header">
            <div
              className="session-panel-tabs"
              role="tablist"
              aria-label={ui.sessionPanel}
            >
              {tabs.map((tab) => (
                <button
                  title={tab.label}
                  key={tab.id}
                  type="button"
                  role="tab"
                  id={`session-panel-tab-${tab.id}`}
                  aria-selected={tab.id === active.id}
                  aria-controls={`session-panel-panel-${tab.id}`}
                  className="session-panel-tab"
                  onClick={() => onSelectTab(tab.id)}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="icon-btn session-panel-close"
              aria-label={ui.closeSessionPanel}
              title={ui.closeSessionPanel}
              onClick={onClose}
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
          <div
            className="session-panel-content"
            id={`session-panel-panel-${active.id}`}
            role="tabpanel"
            aria-labelledby={`session-panel-tab-${active.id}`}
          >
            {active.content}
          </div>
        </div>
      </aside>
    </>
  );
}
