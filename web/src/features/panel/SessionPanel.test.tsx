// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  DEFAULT_PANEL_WIDTH,
  PANEL_WIDTH_KEY,
  SessionPanel,
} from "./SessionPanel";

const tabs = [
  { id: "board", label: "Board", content: <p>Board content</p> },
  { id: "notes", label: "Notes", content: <p>Notes content</p> },
];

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
  window.localStorage.removeItem(PANEL_WIDTH_KEY);
  vi.unstubAllGlobals();
});

function narrow() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: true,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

it("adjusts and remembers the panel width through the separator", () => {
  render(
    <SessionPanel
      tabs={tabs}
      activeTab="board"
      onSelectTab={() => {}}
      onClose={() => {}}
    />,
  );
  const separator = screen.getByRole("separator", {
    name: "Resize session panel",
  });
  expect(separator).toHaveAttribute(
    "aria-valuenow",
    String(DEFAULT_PANEL_WIDTH),
  );
  fireEvent.keyDown(separator, { key: "ArrowLeft" });
  expect(separator).toHaveAttribute(
    "aria-valuenow",
    String(DEFAULT_PANEL_WIDTH + 16),
  );
  expect(window.localStorage.getItem(PANEL_WIDTH_KEY)).toBe(
    String(DEFAULT_PANEL_WIDTH + 16),
  );
  fireEvent.keyDown(separator, { key: "ArrowRight", shiftKey: true });
  expect(separator).toHaveAttribute(
    "aria-valuenow",
    String(DEFAULT_PANEL_WIDTH + 16 - 64),
  );
  fireEvent.keyDown(separator, { key: "ArrowLeft", shiftKey: true });
  fireEvent.keyDown(separator, { key: "ArrowLeft", shiftKey: true });
  fireEvent.keyDown(separator, { key: "ArrowLeft", shiftKey: true });
  fireEvent.keyDown(separator, { key: "ArrowLeft", shiftKey: true });
  expect(separator).toHaveAttribute("aria-valuenow", String(568));
  fireEvent.keyDown(separator, { key: "Home" });
  expect(separator).toHaveAttribute(
    "aria-valuenow",
    String(DEFAULT_PANEL_WIDTH),
  );
  expect(window.localStorage.getItem(PANEL_WIDTH_KEY)).toBeNull();
});

it("reads a remembered width on the next visit", () => {
  window.localStorage.setItem(PANEL_WIDTH_KEY, "420");
  render(
    <SessionPanel
      tabs={tabs}
      activeTab="board"
      onSelectTab={() => {}}
      onClose={() => {}}
    />,
  );
  expect(
    screen.getByRole("separator", { name: "Resize session panel" }),
  ).toHaveAttribute("aria-valuenow", "420");
});

it("dismisses the narrow drawer from overlay, close and Escape", () => {
  narrow();
  const close = vi.fn();
  render(
    <SessionPanel
      tabs={tabs}
      activeTab="board"
      onSelectTab={() => {}}
      onClose={close}
    />,
  );
  expect(
    screen.queryByRole("separator", { name: "Resize session panel" }),
  ).toBeNull();
  const [overlay, button] = screen.getAllByRole("button", {
    name: "Close panel",
  });
  fireEvent.click(overlay);
  expect(close).toHaveBeenCalledTimes(1);
  fireEvent.click(button);
  expect(close).toHaveBeenCalledTimes(2);
  fireEvent.keyDown(window, { key: "Escape" });
  expect(close).toHaveBeenCalledTimes(3);
});
