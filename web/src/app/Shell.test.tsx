// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  MAX_SIDEBAR_WIDTH,
  MIN_SIDEBAR_WIDTH,
  Shell,
  SIDEBAR_KEY,
  SIDEBAR_WIDTH_KEY,
} from "./Shell";

beforeEach(() => {
  const data = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (name: string) => data.get(name) ?? null,
      setItem: (name: string, value: string) => data.set(name, value),
      removeItem: (name: string) => data.delete(name),
      clear: () => data.clear(),
    },
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function renderShell(
  overrides: Partial<Parameters<typeof Shell>[0]> = {},
  sidebar = (close: () => void) => (
    <button type="button" onClick={close}>
      New chat
    </button>
  ),
) {
  const onSignOut = vi.fn();
  const view = render(
    <Shell onSignOut={onSignOut} sidebar={sidebar} {...overrides}>
      <p>Page content</p>
    </Shell>,
  );
  return { ...view, onSignOut };
}

it("provides banner, navigation, main and skip-link landmarks", () => {
  renderShell();
  expect(screen.getByRole("banner")).toBeTruthy();
  const productMark = screen.getByRole("link", { name: "aodev" });
  expect(productMark).toBeTruthy();
  expect(productMark.getAttribute("title")).toBe(`aodev ${__UI_VERSION__}`);
  expect(
    screen.getByRole("navigation", { name: "Primary navigation" }),
  ).toBeTruthy();
  expect(screen.getByRole("navigation", { name: "Sessions" })).toBeTruthy();
  const main = screen.getByRole("main");
  expect(main.id).toBe("main-content");
  expect(main.getAttribute("tabindex")).toBe("-1");
  expect(
    screen.getByRole("link", { name: "Skip to content" }).getAttribute("href"),
  ).toBe("#main-content");
  expect(screen.getByText("Page content")).toBeTruthy();
});

it("links to System and signs out from the top bar", () => {
  const { onSignOut } = renderShell();
  expect(
    screen.getByRole("link", { name: /System/ }).getAttribute("href"),
  ).toBe("#/system");
  const systemLink = screen.getByRole("link", { name: /System/ });
  expect(systemLink.firstElementChild?.classList.contains("status-dot")).toBe(
    true,
  );
  expect(screen.getByText("No request has completed yet")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(onSignOut).toHaveBeenCalledOnce();
});

it("shows capability-aware page links in the top navigation", async () => {
  renderShell({ rolesAvailable: true });
  const topNavigation = screen.getByRole("navigation", {
    name: "Primary navigation",
  });
  const links = Array.from(topNavigation.querySelectorAll("a"));
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "#/projects",
    "#/agents",
    "#/roles",
    "#/skills",
  ]);
  const user = userEvent.setup();
  links[0].focus();
  for (const link of links.slice(1)) {
    await user.tab();
    expect(document.activeElement).toBe(link);
  }
  expect(topNavigation.querySelector('a[href="#/integrations"]')).toBeNull();
  expect(
    topNavigation.parentElement?.querySelector('a[href="#/system"]'),
  ).toBeTruthy();
  expect(
    topNavigation.parentElement?.querySelector(".header-account button")
      ?.textContent,
  ).toBe("Sign out");
});

it("preserves navigation order when some destinations are unavailable", () => {
  renderShell({ agentsAvailable: false, rolesAvailable: true });
  const links = screen
    .getByRole("navigation", { name: "Primary navigation" })
    .querySelectorAll("a");
  expect(Array.from(links, (link) => link.getAttribute("href"))).toEqual([
    "#/projects",
    "#/roles",
    "#/skills",
  ]);
});

it("hides top navigation links without their capability", () => {
  renderShell({
    agentsAvailable: false,
    skillsAvailable: false,
    projectsAvailable: false,
  });
  const topNavigation = screen.getByRole("navigation", {
    name: "Primary navigation",
  });
  expect(topNavigation.querySelector('a[href="#/agents"]')).toBeNull();
  expect(topNavigation.querySelector('a[href="#/skills"]')).toBeNull();
  expect(topNavigation.querySelector('a[href="#/projects"]')).toBeNull();
  expect(topNavigation.querySelector('a[href="#/roles"]')).toBeNull();
  expect(topNavigation.querySelector('a[href="#/integrations"]')).toBeNull();
  expect(
    topNavigation.parentElement?.querySelector('a[href="#/system"]'),
  ).toBeTruthy();
});

it("shows Roles only when the role capability is available", () => {
  const view = renderShell({ rolesAvailable: true, route: { name: "roles" } });
  const roles = screen
    .getByRole("navigation", { name: "Primary navigation" })
    .querySelector('a[href="#/roles"]');
  expect(roles?.getAttribute("aria-current")).toBe("page");
  view.rerender(
    <Shell
      onSignOut={() => {}}
      sidebar={() => null}
      rolesAvailable={false}
      route={{ name: "roles" }}
    >
      <p>Page content</p>
    </Shell>,
  );
  expect(
    screen
      .getByRole("navigation", { name: "Primary navigation" })
      .querySelector('a[href="#/roles"]'),
  ).toBeNull();
});

it("highlights Agents for the list and detail routes", () => {
  const agentsLink = () =>
    screen
      .getByRole("navigation", { name: "Primary navigation" })
      .querySelector('a[href="#/agents"]');
  const view = renderShell({ route: { name: "agents" } });
  expect(agentsLink()?.getAttribute("aria-current")).toBe("page");
  view.rerender(
    <Shell
      onSignOut={() => {}}
      sidebar={(close) => (
        <button type="button" onClick={close}>
          New chat
        </button>
      )}
      route={{ name: "agent", agentId: "writer" }}
    >
      <p>Page content</p>
    </Shell>,
  );
  expect(agentsLink()?.getAttribute("aria-current")).toBe("page");
});

it("resizes the sidebar with the keyboard and remembers the width", () => {
  renderShell();
  const resizer = screen.getByRole("separator", {
    name: "Resize session sidebar",
  });
  const shell = document.querySelector(".shell");
  expect(resizer.getAttribute("tabindex")).toBe("0");
  expect(resizer.getAttribute("aria-valuemin")).toBe(String(MIN_SIDEBAR_WIDTH));
  expect(resizer.getAttribute("aria-valuemax")).toBe(String(MAX_SIDEBAR_WIDTH));
  expect(resizer.getAttribute("aria-valuenow")).toBe("260");
  expect(shell?.getAttribute("style")).toContain("--sidebar-width: 260px");

  fireEvent.keyDown(resizer, { key: "ArrowRight" });
  expect(resizer.getAttribute("aria-valuenow")).toBe("276");
  expect(shell?.getAttribute("style")).toContain("--sidebar-width: 276px");
  expect(window.localStorage.getItem(SIDEBAR_WIDTH_KEY)).toBe("276");

  fireEvent.keyDown(resizer, { key: "ArrowRight", shiftKey: true });
  expect(resizer.getAttribute("aria-valuenow")).toBe("340");

  fireEvent.keyDown(resizer, { key: "ArrowLeft" });
  expect(resizer.getAttribute("aria-valuenow")).toBe("324");

  fireEvent.keyDown(resizer, { key: "Home" });
  expect(resizer.getAttribute("aria-valuenow")).toBe("260");
  expect(window.localStorage.getItem(SIDEBAR_WIDTH_KEY)).toBeNull();

  fireEvent.keyDown(resizer, { key: "ArrowRight" });
  fireEvent.doubleClick(resizer);
  expect(resizer.getAttribute("aria-valuenow")).toBe("260");
  expect(window.localStorage.getItem(SIDEBAR_WIDTH_KEY)).toBeNull();
});

it("restores a remembered sidebar width and clamps stored bounds", () => {
  window.localStorage.setItem(SIDEBAR_WIDTH_KEY, "320");
  const first = renderShell();
  const resizer = screen.getByRole("separator", {
    name: "Resize session sidebar",
  });
  expect(resizer.getAttribute("aria-valuenow")).toBe("320");
  expect(document.querySelector(".shell")?.getAttribute("style")).toContain(
    "--sidebar-width: 320px",
  );
  first.unmount();

  window.localStorage.setItem(SIDEBAR_WIDTH_KEY, "9999");
  renderShell();
  expect(
    screen
      .getByRole("separator", { name: "Resize session sidebar" })
      .getAttribute("aria-valuenow"),
  ).toBe(String(MAX_SIDEBAR_WIDTH));
});

it("drags the sidebar wider and persists the width on release", () => {
  renderShell();
  const resizer = screen.getByRole("separator", {
    name: "Resize session sidebar",
  });
  const shell = document.querySelector(".shell");
  fireEvent.pointerDown(resizer, { button: 0, pointerId: 1, clientX: 260 });
  fireEvent.pointerMove(resizer, { pointerId: 1, clientX: 300 });
  expect(shell?.getAttribute("style")).toContain("--sidebar-width: 300px");
  expect(window.localStorage.getItem(SIDEBAR_WIDTH_KEY)).toBeNull();
  fireEvent.pointerUp(resizer, { pointerId: 1, clientX: 300 });
  expect(window.localStorage.getItem(SIDEBAR_WIDTH_KEY)).toBe("300");
});

it("persists a collapsed sidebar across remounts", () => {
  const first = renderShell();
  fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  expect(document.querySelector(".shell")?.className).toContain(
    "sidebar-collapsed",
  );
  expect(window.localStorage.getItem(SIDEBAR_KEY)).toBe("collapsed");
  first.unmount();
  renderShell();
  const shell = document.querySelector(".shell");
  expect(shell?.className).toContain("sidebar-collapsed");
  expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
});

it("opens the narrow drawer with focus and restores focus on Escape", () => {
  renderShell();
  const menu = screen.getByRole("button", { name: "Sessions" });
  const navigation = screen.getByRole("navigation", {
    name: "Sessions",
  });
  fireEvent.click(menu);
  expect(menu.getAttribute("aria-expanded")).toBe("true");
  expect(navigation.className).toContain("open");
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "New chat" }),
  );
  fireEvent.keyDown(window, { key: "Escape" });
  expect(menu.getAttribute("aria-expanded")).toBe("false");
  expect(navigation.className).not.toContain("open");
  expect(document.activeElement).toBe(menu);
});

it("closes the drawer on overlay activation and on navigation", () => {
  renderShell({}, (closeNavigation) => (
    <button type="button" onClick={closeNavigation}>
      Navigate
    </button>
  ));
  const menu = screen.getByRole("button", { name: "Sessions" });
  fireEvent.click(menu);
  fireEvent.click(screen.getByRole("button", { name: "Close navigation" }));
  expect(menu.getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(menu);
  fireEvent.click(screen.getByRole("button", { name: "Navigate" }));
  expect(menu.getAttribute("aria-expanded")).toBe("false");
});

it("closes the drawer when the route changes", () => {
  type ShellProps = Parameters<typeof Shell>[0];
  const shell = (route: ShellProps["route"]) => (
    <Shell
      onSignOut={() => {}}
      sidebar={(close) => (
        <button type="button" onClick={close}>
          New chat
        </button>
      )}
      route={route}
    >
      <p>Page content</p>
    </Shell>
  );
  const view = render(shell({ name: "agents" }));
  const menu = screen.getByRole("button", { name: "Sessions" });
  fireEvent.click(menu);
  expect(menu.getAttribute("aria-expanded")).toBe("true");
  // A destination chosen outside the drawer dismisses it.
  view.rerender(shell({ name: "skills" }));
  expect(menu.getAttribute("aria-expanded")).toBe("false");
  expect(
    screen.getByRole("navigation", { name: "Sessions" }).className,
  ).not.toContain("open");
});
