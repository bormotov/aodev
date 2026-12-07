import type { components } from "../../api/schema";

export type Event = components["schemas"]["Event"];
type Author = components["schemas"]["Author"];
type Message = components["schemas"]["Message"];

export interface DraftStep {
  step: number;
  author?: Author;
  content: { type: "text" | "reasoning"; text: string }[];
  message?: Message;
}
export interface DraftTool {
  id: string;
  name: string;
  arguments?: Record<string, unknown>;
  label?: string;
  caller?: Author;
  executor?: Author;
}
/** A tool result at its own arrival position, associated with its call. */
export interface DraftToolResult {
  id: string; // tool_call_id the result belongs to
  result: string;
  author?: Author;
  message?: Message;
}
export interface TurnState {
  lastId: number;
  steps: DraftStep[];
  tools: DraftTool[];
  results: DraftToolResult[];
  order: (
    | {
        kind: "step";
        index: number;
      }
    | { kind: "tool"; id: string }
    | { kind: "tool-result"; toolId: string }
  )[];
  terminal?: components["schemas"]["Turn"];
}
export const emptyTurn: TurnState = {
  lastId: 0,
  steps: [],
  tools: [],
  results: [],
  order: [],
};

export function reduceTurn(
  state: TurnState,
  id: number,
  event: Event,
): TurnState {
  if (id <= state.lastId) return state;
  const next = {
    ...state,
    lastId: id,
    steps: state.steps.map((step) => ({ ...step })),
    tools: state.tools.map((tool) => ({ ...tool })),
    results: [...state.results],
    order: [...state.order],
  };
  if (
    (event.type === "model.delta" || event.type === "model.responded") &&
    event.step
  ) {
    const author = event.author ?? event.message?.author;
    let step = next.steps.find(
      (entry) =>
        entry.step === event.step &&
        entry.author?.kind === author?.kind &&
        entry.author?.id === author?.id,
    );
    if (!step && event.type === "model.responded" && author && event.message) {
      // Older v1 deltas have no author until the authoritative message arrives.
      step = next.steps.find(
        (entry) => entry.step === event.step && !entry.author,
      );
      if (step) step.author = author;
    }
    if (!step) {
      step = { step: event.step, author, content: [] };
      next.order.push({ kind: "step", index: next.steps.length });
      next.steps.push(step);
    }
    if (
      event.type === "model.delta" &&
      !step.message &&
      event.text &&
      (event.part === "reasoning" || event.part === "text")
    ) {
      const last = step.content.at(-1);
      step.content =
        last?.type === event.part
          ? [
              ...step.content.slice(0, -1),
              { ...last, text: last.text + event.text },
            ]
          : [...step.content, { type: event.part, text: event.text }];
    }
    if (event.type === "model.responded" && event.message) {
      step.message = event.message;
      step.content = [];
    }
  }
  if (
    event.type === "tool.called" &&
    event.tool_call &&
    !next.tools.some((tool) => tool.id === event.tool_call?.id)
  ) {
    next.tools.push({
      ...event.tool_call,
      caller: event.author,
      executor: event.tool_author,
    });
    next.order.push({ kind: "tool", id: event.tool_call.id });
  }
  if (event.type === "tool.returned" && event.tool_call_id) {
    const message = event.message?.role === "tool" ? event.message : undefined;
    const resultText =
      message?.content
        .filter((p) => p.type === "text" && typeof p.text === "string")
        .map((p) => p.text)
        .join("") ??
      event.tool_result ??
      "";
    // A result occupies its own arrival position in the draft, associated with
    // its call by tool_call_id. Results without a matching call stay visible as
    // standalone result rows.
    next.results.push({
      id: event.tool_call_id,
      result: resultText,
      author: event.author ?? message?.author,
      message,
    });
    next.order.push({ kind: "tool-result", toolId: event.tool_call_id });
  }
  if (
    ["turn.finished", "turn.failed", "turn.cancelled"].includes(event.type) &&
    event.turn
  )
    next.terminal = event.turn;
  return next;
}
