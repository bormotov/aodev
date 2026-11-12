import type { components } from "../../api/schema";

export type Event = components["schemas"]["Event"];
export interface DraftStep {
  step: number;
  text: string;
  reasoning: string;
  message?: components["schemas"]["Message"];
}
export interface DraftTool {
  id: string;
  name: string;
  arguments?: Record<string, unknown>;
  result?: string;
}
export interface TurnState {
  lastId: number;
  steps: DraftStep[];
  tools: DraftTool[];
  order: ({ kind: "step"; step: number } | { kind: "tool"; id: string })[];
  terminal?: components["schemas"]["Turn"];
}
export const emptyTurn: TurnState = {
  lastId: 0,
  steps: [],
  tools: [],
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
    order: [...state.order],
  };
  if (
    (event.type === "model.delta" || event.type === "model.responded") &&
    event.step
  ) {
    let step = next.steps.find((entry) => entry.step === event.step);
    if (!step) {
      step = { step: event.step, text: "", reasoning: "" };
      next.steps.push(step);
      next.order.push({ kind: "step", step: event.step });
    }
    if (event.type === "model.delta" && event.text) {
      if (event.part === "reasoning") step.reasoning += event.text;
      else if (event.part === "text") step.text += event.text;
    }
    if (event.type === "model.responded" && event.message) {
      step.message = event.message;
      step.text = event.message.content
        .filter((p) => p.type === "text" && typeof p.text === "string")
        .map((p) => p.text as string)
        .join("");
      step.reasoning = event.message.content
        .filter((p) => p.type === "reasoning" && typeof p.text === "string")
        .map((p) => p.text as string)
        .join("");
    }
  }
  if (
    event.type === "tool.called" &&
    event.tool_call &&
    !next.tools.some((tool) => tool.id === event.tool_call?.id)
  ) {
    next.tools.push({ ...event.tool_call });
    next.order.push({ kind: "tool", id: event.tool_call.id });
  }
  if (event.type === "tool.returned" && event.tool_call_id) {
    const tool = next.tools.find((entry) => entry.id === event.tool_call_id);
    if (tool)
      tool.result =
        event.message?.role === "tool"
          ? event.message.content
              .filter((p) => p.type === "text" && typeof p.text === "string")
              .map((p) => p.text as string)
              .join("")
          : event.tool_result;
  }
  if (
    ["turn.finished", "turn.failed", "turn.cancelled"].includes(event.type) &&
    event.turn
  )
    next.terminal = event.turn;
  return next;
}
