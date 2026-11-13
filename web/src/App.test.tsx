// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Root } from "./App";

const clearConnection = vi.hoisted(() => vi.fn());
vi.mock("./features/connection/Connection", () => ({
  consumeLoginFragment: () => {},
  clearConnection,
  Connection: ({ onConnect }: { onConnect: (value: object) => void }) => (
    <button
      type="button"
      onClick={() =>
        onConnect({
          baseUrl: "",
          token: "",
          implementation: "test",
          version: "1",
          capabilities: [],
        })
      }
    >
      Connect
    </button>
  ),
}));
vi.mock("./features/sessions/Sessions", () => ({
  Sessions: () => (
    <details>
      <summary>New session</summary>
    </details>
  ),
}));
vi.mock("./features/chat/Chat", () => ({
  Chat: ({
    onMissing,
    sessionId,
  }: {
    onMissing: (id: string) => void;
    sessionId: string;
  }) => (
    <button type="button" onClick={() => onMissing(sessionId)}>
      Mark missing
    </button>
  ),
}));
afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
});

it("shows an unknown route with sign-in and a link to sessions once connected", () => {
  window.history.replaceState(null, "", "/#/unknown");
  render(<Root />);
  expect(screen.getByText("Page not found")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Connect" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  expect(screen.getByText("Page not found")).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "Back to sessions" }).getAttribute("href"),
  ).toBe("#/");
});

it("offers sign-in with a missing-session view after signing out", () => {
  window.history.replaceState(null, "", "/#/sessions/missing");
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  fireEvent.click(screen.getByRole("button", { name: "Mark missing" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(screen.getByText("Session not found")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Connect" })).toBeTruthy();
});

it("opens the narrow drawer with focus and returns focus on Escape", () => {
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  const button = screen.getByRole("button", { name: "Sessions" });
  fireEvent.click(button);
  expect(document.activeElement?.textContent).toBe("New session");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(document.activeElement).toBe(button);
  expect(button.getAttribute("aria-expanded")).toBe("false");
});

it("clears credentials and returns to sign-in on sign-out", () => {
  render(<Root />);
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(clearConnection).toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Connect" })).toBeTruthy();
});
