// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Shell, SIDEBAR_KEY } from "./Shell";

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
  expect(screen.getByRole("link", { name: "aodev" })).toBeTruthy();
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
  expect(screen.getByText("No request has completed yet")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(onSignOut).toHaveBeenCalledOnce();
});

it("shows capability-aware page links in the top navigation", () => {
  renderShell();
  const topNavigation = screen.getByRole("navigation", {
    name: "Primary navigation",
  });
  const links = Array.from(topNavigation.querySelectorAll("a"));
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "#/agents",
    "#/skills",
    "#/projects",
  ]);
  expect(topNavigation.querySelector('a[href="#/integrations"]')).toBeNull();
  expect(
    topNavigation.parentElement?.querySelector('a[href="#/system"]'),
  ).toBeTruthy();
  expect(
    topNavigation.parentElement?.querySelector(".header-account button")
      ?.textContent,
  ).toBe("Sign out");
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
  expect(topNavigation.querySelector('a[href="#/integrations"]')).toBeNull();
  expect(
    topNavigation.parentElement?.querySelector('a[href="#/system"]'),
  ).toBeTruthy();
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
