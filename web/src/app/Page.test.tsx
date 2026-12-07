// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useLayoutEffect } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { Page } from "./Page";

afterEach(cleanup);

it("composes a title, breadcrumbs, actions, content and footer", () => {
  const { container } = render(
    <Page
      title="System"
      breadcrumbs={[{ label: "Home", href: "#/" }, { label: "System" }]}
      actions={<button type="button">Refresh</button>}
      footer={<p>Footer content</p>}
    >
      <p>Page content</p>
    </Page>,
  );
  expect(
    screen.getByRole("heading", { level: 1, name: "System" }),
  ).toBeTruthy();
  const breadcrumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
  expect(breadcrumbs.querySelector('a[href="#/"]')?.textContent).toBe("Home");
  expect(breadcrumbs.querySelector('[aria-current="page"]')?.textContent).toBe(
    "System",
  );
  expect(screen.getByRole("button", { name: "Refresh" })).toBeTruthy();
  expect(screen.getByText("Page content")).toBeTruthy();
  expect(container.querySelector(".page-content")?.textContent).toBe(
    "Page content",
  );
  expect(container.querySelector(".page-footer")?.textContent).toBe(
    "Footer content",
  );
});

it("omits the footer entirely when a page has none", () => {
  const { container } = render(<Page title="System">Content</Page>);
  expect(container.querySelector(".page-footer")).toBeNull();
});

it("focuses the page title by default", () => {
  render(<Page title="System">Content</Page>);
  expect(document.activeElement).toBe(
    screen.getByRole("heading", { level: 1, name: "System" }),
  );
});

it("prefers a marked autofocus target such as a composer", () => {
  render(
    <Page
      title="Conversation"
      footer={<textarea aria-label="Message" data-autofocus />}
    >
      Transcript
    </Page>,
  );
  expect(document.activeElement).toBe(screen.getByLabelText("Message"));
});

it("focuses the marked target during the commit, before passive effects", () => {
  let focusedDuringCommit: Element | null = null;
  // A parent's layout effect runs after its child's, so this probe observes the
  // active element after Page has applied focus but before passive effects run.
  function CommitProbe() {
    useLayoutEffect(() => {
      focusedDuringCommit = document.activeElement;
    });
    return (
      <Page
        title="Conversation"
        footer={<textarea aria-label="Commit composer" data-autofocus />}
      >
        Transcript
      </Page>
    );
  }
  render(<CommitProbe />);
  expect(focusedDuringCommit).toBe(screen.getByLabelText("Commit composer"));
});

it("moves focus to the new title on a page transition", () => {
  const { rerender } = render(<Page title="First">One</Page>);
  const first = screen.getByRole("heading", { level: 1, name: "First" });
  expect(document.activeElement).toBe(first);
  rerender(
    <Page title="Second" focusKey="second">
      Two
    </Page>,
  );
  expect(document.activeElement).toBe(
    screen.getByRole("heading", { level: 1, name: "Second" }),
  );
});

it("does not steal focus when only asynchronous content changes", () => {
  const { rerender } = render(<Page title="Conversation">Loading</Page>);
  const title = screen.getByRole("heading", {
    level: 1,
    name: "Conversation",
  });
  rerender(<Page title="A real session title">Loaded</Page>);
  expect(document.activeElement).toBe(title);
});

it("keeps action behaviour stable", () => {
  const action = vi.fn();
  render(
    <Page
      title="System"
      actions={
        <button type="button" onClick={action}>
          Go
        </button>
      }
    >
      Content
    </Page>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Go" }));
  expect(action).toHaveBeenCalledOnce();
});
