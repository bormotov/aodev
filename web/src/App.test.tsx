// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Root } from "./App";

vi.mock("./features/connection/Connection", () => ({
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
afterEach(cleanup);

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
