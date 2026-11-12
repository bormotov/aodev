// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { TranscriptMessage } from "./Chat";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("renders Markdown without HTML, unsafe links or remote images, and copies code", () => {
  const writeText = vi.fn();
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        content: [
          {
            type: "text",
            text: "<script>alert(1)</script>\n\n![x](https://example.test/a.png) [bad](javascript:alert(1)) [ok](https://example.test)\n\n```\nconst a = 1;\n```",
          },
        ],
      }}
    />,
  );
  expect(container.querySelector("script, img")).toBeNull();
  expect(container.querySelector('a[href^="javascript:"]')).toBeNull();
  expect(screen.getByRole("link", { name: "ok" }).getAttribute("rel")).toBe(
    "noopener noreferrer",
  );
  fireEvent.click(screen.getByRole("button", { name: "Copy code" }));
  expect(writeText).toHaveBeenCalledWith("const a = 1;\n");
});
it("collapses reasoning, ignores unknown parts and displays generation metadata", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        content: [
          { type: "reasoning", text: "private thought" },
          { type: "future", payload: "ignored" },
          { type: "text", text: "answer" },
        ],
        generation: {
          backend_id: "stub",
          model: "model-x",
          usage: { prompt_tokens: 3, completion_tokens: 2 },
        },
      }}
    />,
  );
  expect(container.querySelector("details")?.open).toBe(false);
  expect(screen.getByText("private thought")).toBeTruthy();
  expect(screen.getByText("answer")).toBeTruthy();
  expect(container.textContent).toContain("model-x");
  expect(container.textContent).not.toContain("ignored");
});
