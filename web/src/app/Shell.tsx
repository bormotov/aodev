import {
  type CSSProperties,
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { type Status, StatusDot } from "../components/ui";
import { text as ui } from "../strings";
import { type Route, routeHref } from "./routes";

export const SIDEBAR_KEY = "aodev.sidebar";
export const SIDEBAR_WIDTH_KEY = "aodev.sidebarWidth";
export const DEFAULT_SIDEBAR_WIDTH = 260;
export const MIN_SIDEBAR_WIDTH = 220;
export const MAX_SIDEBAR_WIDTH = 420;

export function clampSidebarWidth(value: number): number {
  return Math.min(
    Math.max(Math.round(value), MIN_SIDEBAR_WIDTH),
    MAX_SIDEBAR_WIDTH,
  );
}

function readCollapsed(): boolean {
  try {
    return window.localStorage?.getItem(SIDEBAR_KEY) === "collapsed";
  } catch {
    return false;
  }
}

function saveCollapsed(collapsed: boolean): void {
  try {
    window.localStorage?.setItem(
      SIDEBAR_KEY,
      collapsed ? "collapsed" : "expanded",
    );
  } catch {
    // Preferences are optional; a blocked storage API must not break the shell.
  }
}

function readSidebarWidth(): number {
  try {
    const raw = window.localStorage?.getItem(SIDEBAR_WIDTH_KEY);
    const value = raw === null ? Number.NaN : Number(raw);
    return Number.isFinite(value)
      ? clampSidebarWidth(value)
      : DEFAULT_SIDEBAR_WIDTH;
  } catch {
    return DEFAULT_SIDEBAR_WIDTH;
  }
}

function saveSidebarWidth(width: number | null): void {
  try {
    if (width === null) window.localStorage?.removeItem(SIDEBAR_WIDTH_KEY);
    else
      window.localStorage?.setItem(
        SIDEBAR_WIDTH_KEY,
        String(Math.round(width)),
      );
  } catch {
    // Preferences are optional; a blocked storage API must not break the shell.
  }
}

const statusLabel: Record<Status, string> = {
  ok: ui.connectionOk,
  error: ui.connectionError,
  pending: ui.connectionPending,
  unknown: ui.connectionUnknown,
};

/**
 * Authenticated application frame.
 *
 * Owns the skip link, banner header, navigation landmark and main landmark.
 * The banner is the single global header: it holds the product mark, the
 * narrow-screen drawer opener and the wide-screen collapse control. Server
 * capabilities determine which page destinations appear in the top bar. The
 * sidebar can be collapsed on wide screens (persisted) and opens as an overlay
 * drawer on narrow screens (dismissed by Escape, the overlay or a navigation
 * action, restoring focus to the opening control).
 */
export function Shell({
  onSignOut,
  sidebar,
  route,
  agentsAvailable = true,
  rolesAvailable = false,
  skillsAvailable = true,
  projectsAvailable = true,
  changePlanReviewAvailable = false,
  appliedPlansTopLinkAvailable = true,
  connectionState = "unknown",
  children,
}: {
  onSignOut: () => void;
  sidebar: (closeNavigation: () => void) => ReactNode;
  route?: Route;
  agentsAvailable?: boolean;
  rolesAvailable?: boolean;
  skillsAvailable?: boolean;
  projectsAvailable?: boolean;
  changePlanReviewAvailable?: boolean;
  appliedPlansTopLinkAvailable?: boolean;
  connectionState?: Status;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [sidebarWidth, setSidebarWidth] = useState(readSidebarWidth);
  const [resizing, setResizing] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const navigation = useRef<HTMLElement>(null);
  const widthDrag = useRef<number | null>(null);
  const closeNavigation = useCallback(() => setDrawerOpen(false), []);
  const commitSidebarWidth = (value: number | null) => {
    const next =
      value === null ? DEFAULT_SIDEBAR_WIDTH : clampSidebarWidth(value);
    setSidebarWidth(next);
    saveSidebarWidth(value === null ? null : next);
  };
  useEffect(() => saveCollapsed(collapsed), [collapsed]);
  // Any route change is a navigation action, including destinations chosen
  // outside the drawer (the top bar), so the overlay never covers the page it
  // just navigated to.
  const lastRoute = useRef(route);
  useEffect(() => {
    if (lastRoute.current === route) return;
    lastRoute.current = route;
    setDrawerOpen(false);
  }, [route]);
  useEffect(() => {
    if (!drawerOpen) return;
    navigation.current
      ?.querySelector<HTMLElement>(
        "a[href], button:not([disabled]), input, select, textarea, summary",
      )
      ?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setDrawerOpen(false);
      menuButton.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);
  return (
    <div
      className={`shell${collapsed ? " sidebar-collapsed" : ""}${
        resizing ? " sidebar-resizing" : ""
      }`}
      style={{ "--sidebar-width": `${sidebarWidth}px` } as CSSProperties}
    >
      <a className="skip-link" href="#main-content">
        {ui.skipToContent}
      </a>
      <header className="app-header">
        <button
          type="button"
          className="collapse"
          onClick={() => setCollapsed((value) => !value)}
          aria-expanded={!collapsed}
          aria-controls="session-navigation"
          aria-label={collapsed ? ui.expandSidebar : ui.collapseSidebar}
          title={collapsed ? ui.expandSidebar : ui.collapseSidebar}
        >
          <span aria-hidden="true">{collapsed ? "»" : "«"}</span>
        </button>
        <a
          className="product-mark"
          href={routeHref({ name: "landing" })}
          title={`aodev ${__UI_VERSION__}`}
        >
          aodev
        </a>
        <button
          title={ui.sessions}
          type="button"
          ref={menuButton}
          className="menu"
          onClick={() => setDrawerOpen((open) => !open)}
          aria-expanded={drawerOpen}
          aria-controls="session-navigation"
        >
          {ui.sessions}
        </button>
        <nav
          id="primary-navigation"
          className="top-navigation"
          aria-label={ui.primaryNavigation}
        >
          {projectsAvailable && (
            <a
              href={routeHref({ name: "projects" })}
              aria-current={route?.name === "projects" ? "page" : undefined}
            >
              {ui.projects}
            </a>
          )}
          {agentsAvailable && (
            <a
              href={routeHref({ name: "agents" })}
              aria-current={
                route?.name === "agents" || route?.name === "agent"
                  ? "page"
                  : undefined
              }
            >
              {ui.agents}
            </a>
          )}
          {rolesAvailable && (
            <a
              href={routeHref({ name: "roles" })}
              aria-current={route?.name === "roles" ? "page" : undefined}
            >
              {ui.roles}
            </a>
          )}
          {skillsAvailable && (
            <a
              href={routeHref({ name: "skills" })}
              aria-current={route?.name === "skills" ? "page" : undefined}
            >
              {ui.skills}
            </a>
          )}
        </nav>
        <div className="header-account">
          {changePlanReviewAvailable && appliedPlansTopLinkAvailable && (
            <a
              className="plan-history-top-link"
              href={routeHref({ name: "change-plans" })}
              aria-current={route?.name === "change-plans" ? "page" : undefined}
            >
              {ui.plannedConfigChanges}
            </a>
          )}
          <a
            className="system-link"
            href={routeHref({ name: "system" })}
            aria-current={route?.name === "system" ? "page" : undefined}
          >
            <StatusDot
              status={connectionState}
              label={statusLabel[connectionState]}
            />
            {ui.system}
          </a>
          <button
            title={ui.signOut}
            type="button"
            className="btn btn-ghost"
            onClick={onSignOut}
          >
            {ui.signOut}
          </button>
        </div>
      </header>
      <div className="shell-body">
        <nav
          ref={navigation}
          id="session-navigation"
          className={drawerOpen ? "sidebar open" : "sidebar"}
          aria-label={ui.sessions}
        >
          <div className="sidebar-inner">
            {sidebar(closeNavigation)}
            {changePlanReviewAvailable && drawerOpen && (
              <a
                className="plan-history-drawer-link"
                href={routeHref({ name: "change-plans" })}
                aria-current={
                  route?.name === "change-plans" ? "page" : undefined
                }
                onClick={closeNavigation}
              >
                {ui.appliedChangePlans}
              </a>
            )}
          </div>
        </nav>
        <hr
          className="sidebar-resizer"
          aria-orientation="vertical"
          aria-label={ui.resizeSidebar}
          title={ui.resizeSidebar}
          aria-valuemin={MIN_SIDEBAR_WIDTH}
          aria-valuemax={MAX_SIDEBAR_WIDTH}
          aria-valuenow={Math.round(sidebarWidth)}
          tabIndex={0}
          onPointerDown={(event) => {
            if (event.button !== 0) return;
            event.preventDefault();
            widthDrag.current = event.pointerId;
            setResizing(true);
            event.currentTarget.setPointerCapture?.(event.pointerId);
          }}
          onPointerMove={(event) => {
            if (widthDrag.current !== event.pointerId) return;
            const left = navigation.current?.getBoundingClientRect().left ?? 0;
            setSidebarWidth(clampSidebarWidth(event.clientX - left));
          }}
          onPointerUp={(event) => {
            if (widthDrag.current !== event.pointerId) return;
            widthDrag.current = null;
            setResizing(false);
            event.currentTarget.releasePointerCapture?.(event.pointerId);
            const left = navigation.current?.getBoundingClientRect().left ?? 0;
            commitSidebarWidth(event.clientX - left);
          }}
          onPointerCancel={() => {
            widthDrag.current = null;
            setResizing(false);
          }}
          onDoubleClick={() => commitSidebarWidth(null)}
          onKeyDown={(event) => {
            const step = event.shiftKey ? 64 : 16;
            if (event.key === "ArrowLeft") {
              event.preventDefault();
              commitSidebarWidth(sidebarWidth - step);
            } else if (event.key === "ArrowRight") {
              event.preventDefault();
              commitSidebarWidth(sidebarWidth + step);
            } else if (event.key === "Home") {
              event.preventDefault();
              commitSidebarWidth(null);
            }
          }}
        />
        {drawerOpen && (
          <button
            title={ui.closeNavigation}
            type="button"
            className="drawer-overlay"
            aria-label={ui.closeNavigation}
            tabIndex={-1}
            onClick={closeNavigation}
          />
        )}
        <main id="main-content" className="page-main" tabIndex={-1}>
          {children}
        </main>
      </div>
    </div>
  );
}
