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
        author: { kind: "agent", id: "agent-1" },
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
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "reasoning", text: "private thought" },
          { type: "future", payload: "ignored" },
          { type: "text", text: "answer" },
        ],
        generation: {
          backend_id: "stub",
          model: "model-x",
          finish_reason: "stop",
          usage: { prompt_tokens: 3, completion_tokens: 2 },
        },
      }}
    />,
  );
  expect(container.querySelector("details")?.open).toBe(false);
  expect(screen.getByText("private thought")).toBeTruthy();
  expect(screen.getByText("answer")).toBeTruthy();
  expect(container.textContent).toContain(
    "stub · model-x · stop · 3 input tokens · 2 output tokens",
  );
  expect(container.textContent).not.toContain("ignored");
});
it("joins adjacent legacy text parts into a single paragraph", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "text", text: "Hello " },
          { type: "text", text: "world" },
        ],
      }}
    />,
  );
  const paras = container.querySelectorAll("article p");
  expect(paras).toHaveLength(1);
  expect(paras[0].textContent).toBe("Hello world");
});
it("preserves authored Markdown paragraph breaks when joining fragments", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "text", text: "Para one\n\n" },
          { type: "text", text: "Para two" },
        ],
      }}
    />,
  );
  const paras = container.querySelectorAll("article p");
  expect(paras).toHaveLength(2);
  expect(paras[0].textContent).toBe("Para one");
  expect(paras[1].textContent).toBe("Para two");
});
it("does not join text across a reasoning boundary", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "text", text: "Before" },
          { type: "reasoning", text: "private" },
          { type: "text", text: "After" },
        ],
      }}
    />,
  );
  const paras = container.querySelectorAll("article p");
  expect(paras).toHaveLength(2);
  expect(paras[0].textContent).toBe("Before");
  expect(paras[1].textContent).toBe("After");
  expect(container.querySelector("details")?.open).toBe(false);
});
