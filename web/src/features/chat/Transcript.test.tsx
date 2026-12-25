// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { components } from "../../api/schema";
import {
  countExecLines,
  parseExecEnvelope,
  summarizeExecEnvelope,
  TranscriptMessage,
} from "./Chat";
import { buildQuestionPlan } from "./questionPlan";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("highlights recognized mentions and marks assistant messages that need attention", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "mention-user",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [{ type: "text", text: "@Reviewer, typo @Reviewr and @user" }],
        needs_user_attention: true,
      }}
      mentionsEnabled
      mentionNames={["Reviewer"]}
    />,
  );
  expect(container.querySelectorAll(".chat-mention")).toHaveLength(2);
  expect(screen.getByRole("img", { name: "Mentioned you" })).toBeTruthy();
  expect(container.textContent).toContain("typo @Reviewr");
});

it("does not render empty reasoning parts", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "empty-reasoning",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "reasoning", text: "" },
          { type: "reasoning", text: " \n\t " },
          { type: "reasoning", text: "|" },
          { type: "reasoning", text: ">" },
          { type: "reasoning", text: "-" },
        ],
        generation: {
          backend_id: "reflection",
          model: "Beam-1.0-501B-A23B",
          finish_reason: "tool_calls",
        },
        tool_calls: [{ id: "call-1", name: "shell", arguments: {} }],
      }}
    />,
  );

  expect(container.querySelector(".transcript-reasoning")).toBeNull();
  expect(screen.queryByTitle("Thinking")).toBeNull();
  expect(screen.getByText("shell")).toBeTruthy();
});

it("preserves punctuation-only reasoning from other backends", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "punctuation-reasoning",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [{ type: "reasoning", text: "|" }],
        generation: {
          backend_id: "other",
          model: "model-x",
          finish_reason: "stop",
        },
      }}
    />,
  );

  expect(container.querySelector(".transcript-reasoning")?.textContent).toBe(
    "|",
  );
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

it("renders an assistant GFM table inside the transcript", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          {
            type: "text",
            text: "| Artifact | Status |\n| --- | --- |\n| specs | done |\n| tasks | pending |",
          },
        ],
      }}
    />,
  );

  expect(container.querySelector(".markdown-table table")).not.toBeNull();
  expect(
    Array.from(container.querySelectorAll("thead th")).map(
      (cell) => cell.textContent,
    ),
  ).toEqual(["Artifact", "Status"]);
  expect(
    Array.from(container.querySelectorAll("tbody td")).map(
      (cell) => cell.textContent,
    ),
  ).toEqual(["specs", "done", "tasks", "pending"]);
  expect(container.textContent).not.toContain("|");
});
it("collapses reasoning and unknown parts and displays generation metadata", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "reasoning", text: "private thought" },
          { type: "future", payload: "private unknown payload" },
          { type: "text", text: "answer" },
        ],
        generation: {
          backend_id: "stub",
          model: "model-x",
          finish_reason: "stop",
          usage: { prompt_tokens: 3, completion_tokens: 2 },
        },
        tool_calls: [
          { id: "call-1", name: "search", arguments: { q: "test" } },
        ],
      }}
    />,
  );
  expect(container.querySelector("details")?.open).toBe(false);
  expect(screen.getByText("private thought")).toBeTruthy();
  expect(screen.getByText("answer")).toBeTruthy();
  expect(container.textContent).toContain(
    "stub · model-x · stop · 3 input tokens · 2 output tokens",
  );
  expect(container.querySelector(".transcript-block-assistant")).toBeTruthy();
  expect(
    container.querySelectorAll(".transcript-block-auxiliary").length,
  ).toBeGreaterThanOrEqual(3);
  expect(screen.getByText("search").closest("details")).toBeTruthy();
  const unsupported = screen.getByText("Unsupported content: future");
  expect(unsupported.closest("details")).toBeTruthy();
  expect(container.querySelector(".transcript-block-auxiliary")).toBeTruthy();
  expect(container.textContent).not.toContain("private unknown payload");
});

it("starts all disclosures collapsed and opens them independently by keyboard", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "reasoning", text: "private thought" },
          { type: "reasoning", text: " \n\t " },
          { type: "text", text: "answer" },
        ],
        generation: {
          backend_id: "stub",
          model: "model-x",
          finish_reason: "stop",
        },
        tool_calls: [
          { id: "call-1", name: "search", arguments: { q: "test" } },
        ],
      }}
    />,
  );
  for (const title of ["Thinking", "Generation details"]) {
    const disclosure = screen.getByTitle(title);
    expect(disclosure.getAttribute("aria-label")).toBe(title);
    expect(disclosure.textContent).toBe("");
  }
  expect(
    screen.getByTitle("Thinking").querySelector(".transcript-chevron"),
  ).toBeTruthy();
  const details = container.querySelectorAll("details");
  // Thinking, tool call, and generation details each render a disclosure.
  expect(details.length).toBeGreaterThanOrEqual(3);
  // Every disclosure starts collapsed.
  for (const node of details) expect(node.open).toBe(false);
  // Opening one disclosure does not open the others.
  const thinking = details.item(0);
  expect(thinking).not.toBeNull();
  if (!thinking) return;
  const summary = thinking.querySelector("summary");
  expect(summary).not.toBeNull();
  if (summary) fireEvent.click(summary);
  expect(thinking.open).toBe(true);
  for (const node of details) {
    if (node !== thinking) expect(node.open).toBe(false);
  }
  // Expanded disclosure retains its full details.
  expect(container.textContent).toContain("private thought");
  expect(container.textContent).toContain("stub · model-x · stop");
});

it("shows a short exec command as the call preview", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [],
        tool_calls: [
          {
            id: "call-1",
            name: "exec",
            arguments: { command: "uv run script --arg1" },
          },
        ],
      }}
    />,
  );
  expect(screen.getByText("exec: uv run script --arg1")).toBeTruthy();
  expect(container.textContent).toContain("uv run script --arg1");
});

it("shows a path argument as the call preview", () => {
  render(
    <TranscriptMessage
      message={{
        id: "m",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [],
        tool_calls: [
          {
            id: "call-1",
            name: "read",
            arguments: { path: "openspec/changes/x/tasks.md" },
          },
        ],
      }}
    />,
  );
  expect(screen.getByText("read: openspec/changes/x/tasks.md")).toBeTruthy();
});

it("shows the first line of a short result as the result preview", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [{ type: "text", text: "Change archived.\nsecond line" }],
      }}
    />,
  );
  expect(screen.getByText("exec: Change archived.")).toBeTruthy();
  // Full output retained on disclosure.
  expect(container.textContent).toContain("second line");
});

it("prefers a server label on a load_skill call", () => {
  render(
    <TranscriptMessage
      message={{
        id: "assistant-message",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [],
        tool_calls: [
          {
            id: "call-1",
            name: "load_skill",
            arguments: { skill_id: "disk-abc" },
            label: "using-memory",
          },
        ],
      }}
    />,
  );

  expect(screen.getByText("load_skill: using-memory")).toBeTruthy();
});

it("combines a call label with the result preview", () => {
  render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "load_skill" },
        tool_call_id: "call-1",
        content: [{ type: "text", text: "Skill instructions\nbody" }],
      }}
      callLabel="load_skill: using-memory"
    />,
  );

  expect(
    screen.getByText("load_skill: using-memory: Skill instructions"),
  ).toBeTruthy();
});

it("previews readable arguments for other tools", () => {
  render(
    <>
      <TranscriptMessage
        message={{
          id: "search",
          role: "assistant",
          author: { kind: "agent", id: "agent-1" },
          content: [],
          tool_calls: [
            {
              id: "call-1",
              name: "exa_search",
              arguments: { query: "current research" },
            },
          ],
        }}
      />
      <TranscriptMessage
        message={{
          id: "contents",
          role: "assistant",
          author: { kind: "agent", id: "agent-1" },
          content: [],
          tool_calls: [
            {
              id: "call-2",
              name: "exa_contents",
              arguments: {
                urls: ["https://example.test/a", "https://example.test/b"],
              },
            },
          ],
        }}
      />
      <TranscriptMessage
        message={{
          id: "board",
          role: "assistant",
          author: { kind: "agent", id: "agent-1" },
          content: [],
          tool_calls: [
            {
              id: "call-3",
              name: "project_board_add",
              arguments: { title: "Release" },
            },
          ],
        }}
      />
    </>,
  );

  expect(screen.getByText("exa_search: current research")).toBeTruthy();
  expect(screen.getByText("exa_contents: https://example.test/a")).toBeTruthy();
  expect(screen.getByText("project_board_add: Release")).toBeTruthy();
});

it("falls back to the skill ID for an unlabeled historical call", () => {
  render(
    <TranscriptMessage
      message={{
        id: "assistant-message",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [],
        tool_calls: [
          {
            id: "call-1",
            name: "load_skill",
            arguments: { skill_id: "disk-abc" },
          },
        ],
      }}
    />,
  );

  expect(screen.getByText("load_skill: disk-abc")).toBeTruthy();
});

it("truncates long previews with an ellipsis but keeps full content expanded", () => {
  const long = "a".repeat(60);
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [{ type: "text", text: long }],
      }}
    />,
  );
  const summary = container.querySelector(".transcript-disclosure span");
  expect(summary?.textContent).toMatch(/^exec: a{39}…$/);
  expect(container.textContent).toContain(long);
});

it("renders a label-only row for an empty or ambiguous result", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [{ type: "text", text: "" }],
      }}
    />,
  );
  expect(
    screen.getByText(
      (content, element) => element?.tagName === "SPAN" && content === "exec",
    ),
  ).toBeTruthy();
  // No preview row, but the result disclosure still exists.
  expect(container.querySelectorAll("details")).toHaveLength(1);
});

it("shows the exec outcome and output counts", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [
          {
            type: "text",
            text: "exit_code=0\nstdout:\nArchive succeeded.\nsecond line\nstderr:\n(empty)",
          },
        ],
      }}
    />,
  );
  expect(
    screen.getByText(
      (content, element) =>
        element?.tagName === "SPAN" && content === "exec: OK, stdout: 2",
    ),
  ).toBeTruthy();
  // Expanded streams retain their output with explicit labels.
  expect(container.querySelector(".exec-field h4")?.textContent).toBe(
    "exit_code",
  );
  expect(container.querySelector(".exec-value")?.textContent).toBe("0");
  expect(container.textContent).toContain("second line");
  expect(container.textContent).toContain("stderr(empty)");
});

it("exposes a nonzero exec exit, signal and timeout as visible outcomes", () => {
  const cases: Array<[string, string]> = [
    ["exit_code=1\nstdout:\n(empty)\nstderr:\ncommand not found", "EXIT(1)"],
    ["exit_code=-9\nsignal=9\nstdout:\n(empty)\nstderr:\n(empty)", "SIGNAL(9)"],
    [
      "exit_code=\ntimeout=30s\n[timeout] process group stopped\nstdout:\n",
      "TIMEOUT",
    ],
  ];
  for (const [text, outcome] of cases) {
    cleanup();
    render(
      <TranscriptMessage
        message={{
          id: "tool-message",
          role: "tool",
          author: { kind: "tool", id: "exec" },
          tool_call_id: "call-1",
          content: [{ type: "text", text }],
        }}
      />,
    );
    expect(
      screen.getByText(
        (content, element) =>
          element?.tagName === "SPAN" && content.startsWith(`exec: ${outcome}`),
      ),
    ).toBeTruthy();
  }
});

it("renders exec stdout JSON as a collapsible tree", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [
          {
            type: "text",
            text: `exit_code=0\nstdout:\n${JSON.stringify({ changeName: "x", schemaName: "spec-driven" })}\nstderr:\n(empty)`,
          },
        ],
      }}
    />,
  );
  expect(container.querySelector(".exec-value")?.textContent).toBe("0");
  expect(screen.getByText("stdout")).toBeTruthy();
  expect(screen.getByText("stderr")).toBeTruthy();
  expect(
    container.querySelector('.exec-stream [data-format="json"]'),
  ).not.toBeNull();
  expect(screen.getByText("changeName")).toBeTruthy();
});

it("shows a nonzero exit_code as a number in the expanded result", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [
          {
            type: "text",
            text: "exit_code=2\nstdout:\none\nstderr:\n(empty)",
          },
        ],
      }}
    />,
  );
  expect(container.querySelector(".exec-field h4")?.textContent).toBe(
    "exit_code",
  );
  expect(container.querySelector(".exec-value")?.textContent).toBe("2");
});

it("keeps signal and timeout details in the expanded result", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [
          {
            type: "text",
            text: "exit_code=\nsignal=9\nstdout:\n(empty)\nstderr:\n(empty)",
          },
        ],
      }}
    />,
  );
  expect(
    Array.from(container.querySelectorAll(".exec-field h4")).map(
      (node) => node.textContent,
    ),
  ).toEqual(["signal"]);
  expect(container.querySelector(".exec-value")?.textContent).toBe("9");

  cleanup();
  const timeout = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [
          {
            type: "text",
            text: "exit_code=\ntimeout=30s\nstdout:\n(empty)\nstderr:\n(empty)",
          },
        ],
      }}
    />,
  );
  expect(
    Array.from(timeout.container.querySelectorAll(".exec-field h4")).map(
      (node) => node.textContent,
    ),
  ).toEqual(["timeout"]);
  expect(timeout.container.querySelector(".exec-value")?.textContent).toBe(
    "30s",
  );
});

it("keeps a structural-only preview label-only while rendering the tree", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "call-1",
        content: [
          { type: "text", text: '{\n  "ok": true,\n  "detail": "done"\n}' },
        ],
      }}
    />,
  );
  expect(
    screen.getByText(
      (content, element) => element?.tagName === "SPAN" && content === "exec",
    ),
  ).toBeTruthy();
  // Full structured output renders on disclosure.
  expect(container.querySelector('[data-format="json"]')).not.toBeNull();
  expect(screen.getByText("detail")).toBeTruthy();
  expect(screen.getByText('"done"')).toBeTruthy();
});

it("renders a non-exec JSON tool result as a tree", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "lookup_schema" },
        tool_call_id: "call-1",
        content: [
          {
            type: "text",
            text: JSON.stringify({ ok: true, detail: "done" }),
          },
        ],
      }}
    />,
  );
  expect(container.querySelector('[data-format="json"]')).not.toBeNull();
  expect(screen.getByText("detail")).toBeTruthy();
  expect(screen.getByText('"done"')).toBeTruthy();
});

it("keeps non-exec plain text line breaks", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "lookup_schema" },
        tool_call_id: "call-1",
        content: [{ type: "text", text: "Archive succeeded.\n  second line" }],
      }}
    />,
  );
  expect(container.querySelector("pre.tool-result-text")?.textContent).toBe(
    "Archive succeeded.\n  second line",
  );
});

it("renders an unmatched result as its own standalone row", () => {
  render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "orphan" },
        tool_call_id: "no-such-call",
        content: [{ type: "text", text: "standalone result" }],
      }}
    />,
  );
  expect(screen.getByText("orphan: standalone result")).toBeTruthy();
});

it("marks tool results as their own transcript block kind", () => {
  const { container } = render(
    <TranscriptMessage
      message={{
        id: "tool-message",
        role: "tool",
        author: { kind: "tool", id: "test-tool" },
        tool_call_id: "call-1",
        content: [{ type: "text", text: '{"ok":true}' }],
      }}
    />,
  );
  expect(container.querySelector(".transcript-block-tool")).toBeTruthy();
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
          { type: "reasoning", text: "\nthought" },
          { type: "text", text: "After" },
        ],
      }}
    />,
  );
  expect(
    Array.from(
      container.querySelectorAll("article p, article summary"),
      (node) => node.getAttribute("title") ?? node.textContent,
    ),
  ).toEqual(["Before", "Thinking", "After"]);
  expect(container.querySelector(".transcript-reasoning")?.textContent).toBe(
    "private\nthought",
  );
  expect(container.querySelector("details")?.open).toBe(false);
});

type Message = components["schemas"]["Message"];

const QUESTIONS = [
  {
    text: "Which environment should I deploy to?",
    mode: "single",
    options: [
      { label: "Staging", description: "Pre-production environment" },
      { label: "Production" },
    ],
  },
  {
    text: "Which checks should run before the deploy?",
    mode: "multiple",
    options: [{ label: "Unit tests" }, { label: "Integration tests" }],
  },
];

function callMessage(
  id: string,
  callId = "call-ask",
  questions: unknown = QUESTIONS,
): Message {
  return {
    id,
    role: "assistant",
    author: { kind: "agent", id: "agent-1" },
    content: [{ type: "text", text: "Before the call." }],
    tool_calls: [
      { id: callId, name: "ask_user", arguments: { questions } as never },
    ],
  };
}

function resultMessage(id: string, callId: string, text: string): Message {
  return {
    id,
    role: "tool",
    author: { kind: "tool", id: "ask_user" },
    tool_call_id: callId,
    content: [{ type: "text", text }],
  };
}

function renderTranscript(messages: Message[], sourceLabel = "Writer") {
  const plan = buildQuestionPlan(messages);
  return render(
    <div>
      {messages.map((message) => (
        <TranscriptMessage
          key={message.id}
          message={message}
          questions={plan.byMessage.get(message.id)}
          sourceLabel={sourceLabel}
        />
      ))}
    </div>,
  );
}

const ANSWERED_RESULT = JSON.stringify([
  {
    question_id: "q1",
    question: "Which environment should I deploy to?",
    selected: ["Staging"],
  },
  {
    question_id: "q2",
    question: "Which checks should run before the deploy?",
    selected: ["Unit tests", "Integration tests"],
  },
]);

it("renders accepted option labels as a read-only card at the call position", () => {
  const { container } = renderTranscript([
    callMessage("m1"),
    resultMessage("m2", "call-ask", ANSWERED_RESULT),
  ]);
  expect(screen.getByText("Answered")).toBeTruthy();
  expect(screen.getByText("Questions from Writer")).toBeTruthy();
  expect(
    screen.getByText("Which environment should I deploy to?"),
  ).toBeTruthy();
  expect(screen.getByText("Staging")).toBeTruthy();
  expect(screen.getByText("Unit tests")).toBeTruthy();
  expect(screen.getByText("Integration tests")).toBeTruthy();
  // The call and its result no longer render as generic transcript blocks.
  expect(screen.queryByText("ask_user")).toBeNull();
  expect(screen.queryByTitle("Tool result")).toBeNull();
  expect(container.querySelectorAll("details")).toHaveLength(0);
  // Read-only: no answer controls.
  expect(container.querySelector("input, button")).toBeNull();
  // The card sits where the call was authored, after the assistant text.
  const card = screen.getByText("Questions from Writer").closest("section");
  const text = screen.getByText("Before the call.");
  expect(
    text.compareDocumentPosition(card as Node) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it("renders a free-text answer literally", () => {
  renderTranscript([
    callMessage("m1"),
    resultMessage(
      "m2",
      "call-ask",
      JSON.stringify([
        {
          question_id: "q1",
          question: "Which environment should I deploy to?",
          answer: "staging <b>now</b>",
        },
        {
          question_id: "q2",
          question: "Which checks should run before the deploy?",
          selected: ["Unit tests"],
        },
      ]),
    ),
  ]);
  expect(screen.getByText("staging <b>now</b>")).toBeTruthy();
  expect(document.querySelector("b")).toBeNull();
  expect(screen.getByText("Answered")).toBeTruthy();
});

it("marks a declined request as dismissed", () => {
  renderTranscript([
    callMessage("m1"),
    resultMessage("m2", "call-ask", '{"declined": true}'),
  ]);
  expect(screen.getByText("Dismissed")).toBeTruthy();
  expect(
    screen.getByText("Which environment should I deploy to?"),
  ).toBeTruthy();
  expect(screen.queryByText("Staging")).toBeNull();
});

it("keeps a question closed by cancellation visible without answer controls", () => {
  const { container } = renderTranscript([
    callMessage("m1"),
    resultMessage(
      "m2",
      "call-ask",
      "[tool error] Cancelled while waiting for user input.",
    ),
  ]);
  expect(screen.getByText("Cancelled")).toBeTruthy();
  expect(
    screen.getByText("Which environment should I deploy to?"),
  ).toBeTruthy();
  expect(container.querySelector("input")).toBeNull();
  expect(screen.queryByTitle("Tool result")).toBeNull();
});

it("links a call and its result across messages and pages", () => {
  renderTranscript([
    callMessage("m-page-1"),
    {
      id: "filler",
      role: "user",
      author: { kind: "human", id: "local-human" },
      content: [{ type: "text", text: "A later page message" }],
    },
    resultMessage("m-page-2", "call-ask", ANSWERED_RESULT),
  ]);
  expect(screen.getByText("Answered")).toBeTruthy();
  expect(screen.getByText("Staging")).toBeTruthy();
  expect(screen.getByText("A later page message")).toBeTruthy();
});

it("pairs repeated call ids with their own results in transcript order", () => {
  renderTranscript([
    callMessage("m-first", "call-dup"),
    resultMessage("r-first", "call-dup", ANSWERED_RESULT),
    callMessage("m-second", "call-dup"),
    resultMessage("r-second", "call-dup", '{"declined": true}'),
  ]);
  expect(screen.getByText("Answered")).toBeTruthy();
  expect(screen.getByText("Dismissed")).toBeTruthy();
  expect(screen.getAllByText("Questions from Writer")).toHaveLength(2);
  // Both linked results are consumed by their own card.
  expect(screen.queryByTitle("Tool result")).toBeNull();
});

it("falls back to generic rendering for unrelated or malformed tool output", () => {
  renderTranscript([
    {
      id: "other",
      role: "assistant",
      author: { kind: "agent", id: "agent-1" },
      content: [],
      tool_calls: [
        { id: "call-search", name: "search", arguments: { q: "tests" } },
      ],
    },
    resultMessage("other-result", "call-search", "[tool result]search"),
    callMessage("m-bad-args", "call-bad", [{ text: "no mode" }]),
    callMessage("m-bad-result-call", "call-ask"),
    resultMessage(
      "m-bad-result",
      "call-ask",
      JSON.stringify({ not: "a list" }),
    ),
    callMessage("m-no-result", "call-open"),
  ]);
  // Unrelated tool call and result keep their generic blocks.
  expect(screen.getByText("search")).toBeTruthy();
  expect(screen.getAllByTitle("Tool result")).toHaveLength(2);
  // Malformed ask_user arguments, an unrecognized result shape and an
  // unresolved call all keep their generic rendering.
  expect(screen.getAllByText("ask_user")).toHaveLength(3);
  expect(screen.queryByText("Answered")).toBeNull();
});

it("summarizes exec outcomes with stdout and stderr line counts", () => {
  const cases: Array<[string, string]> = [
    [
      "exit_code=0\nstdout:\none\ntwo\nstderr:\nwarn",
      "OK, stdout: 2, stderr: 1",
    ],
    ["exit_code=0\nstdout:\n(empty)\nstderr:\n(empty)", "OK, (empty)"],
    ["exit_code=2\nstdout:\none\nstderr:\n(empty)", "EXIT(2), stdout: 1"],
    [
      "exit_code=-9\nsignal=9\nstdout:\n(empty)\nstderr:\n(empty)",
      "SIGNAL(9), (empty)",
    ],
    [
      "exit_code=\ntimeout=30s\n[timeout] process group stopped\nstdout:\n(empty)\nstderr:\n(empty)",
      "TIMEOUT, (empty)",
    ],
  ];
  for (const [text, expected] of cases) {
    const envelope = parseExecEnvelope(text);
    expect(envelope).not.toBeNull();
    if (!envelope) continue;
    expect(summarizeExecEnvelope(envelope)).toBe(expected);
  }
});

it("parses exec stream bodies and removes the empty sentinel", () => {
  expect(
    parseExecEnvelope("exit_code=0\nstdout:\n(empty)\nstderr:\nboom"),
  ).toEqual({
    exitCode: "0",
    signal: undefined,
    timedOut: false,
    stdout: "",
    stderr: "boom",
  });
  expect(parseExecEnvelope("plain output")).toBeNull();
});

it("counts lines ignoring a trailing newline and blank-only streams", () => {
  expect(countExecLines("one\ntwo\n")).toBe(2);
  expect(countExecLines("one\ntwo")).toBe(2);
  expect(countExecLines("")).toBe(0);
  expect(countExecLines("  \n\t")).toBe(0);
});
