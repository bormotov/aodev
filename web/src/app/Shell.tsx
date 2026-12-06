import {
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
  skillsAvailable?: boolean;
  projectsAvailable?: boolean;
  changePlanReviewAvailable?: boolean;
  appliedPlansTopLinkAvailable?: boolean;
  connectionState?: Status;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const navigation = useRef<HTMLElement>(null);
  const closeNavigation = useCallback(() => setDrawerOpen(false), []);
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
    <div className={collapsed ? "shell sidebar-collapsed" : "shell"}>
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
        <a className="product-mark" href={routeHref({ name: "landing" })}>
          aodev
        </a>
        <button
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
          {skillsAvailable && (
            <a
              href={routeHref({ name: "skills" })}
              aria-current={route?.name === "skills" ? "page" : undefined}
            >
              {ui.skills}
            </a>
          )}
          {projectsAvailable && (
            <a
              href={routeHref({ name: "projects" })}
              aria-current={route?.name === "projects" ? "page" : undefined}
            >
              {ui.projects}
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
          <button type="button" className="btn btn-ghost" onClick={onSignOut}>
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
        {drawerOpen && (
          <button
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
