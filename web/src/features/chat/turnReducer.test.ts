import { describe, expect, it } from "vitest";
import { emptyTurn, reduceTurn } from "./turnReducer";

describe("turn reducer", () => {
  it("replays reasoning, text, authoritative messages and tools without duplicates", () => {
    let state = reduceTurn(emptyTurn, 1, {
      type: "model.delta",
      step: 1,
      part: "reasoning",
      text: "think",
    });
    state = reduceTurn(state, 2, {
      type: "model.delta",
      step: 1,
      part: "text",
      text: "partial",
    });
    state = reduceTurn(state, 3, {
      type: "model.responded",
      step: 1,
      message: {
        id: "m1",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "reasoning", text: "think" },
          { type: "text", text: "complete" },
        ],
      },
    });
    state = reduceTurn(state, 4, {
      type: "tool.called",
      tool_call: { id: "c1", name: "echo", arguments: {} },
    });
    state = reduceTurn(state, 5, {
      type: "tool.returned",
      tool_call_id: "c1",
      tool_result: "ok",
    });
    state = reduceTurn(state, 5, {
      type: "tool.returned",
      tool_call_id: "c1",
      tool_result: "duplicate",
    });
    state = reduceTurn(state, 6, {
      type: "model.delta",
      step: 2,
      part: "text",
      text: "final",
    });
    expect(state.steps[0]).toMatchObject({
      text: "complete",
      reasoning: "think",
    });
    expect(state.tools).toMatchObject([{ id: "c1", result: "ok" }]);
    expect(state.steps[1].text).toBe("final");
    expect(state.order).toEqual([
      { kind: "step", step: 1 },
      { kind: "tool", id: "c1" },
      { kind: "step", step: 2 },
    ]);
  });
  it("records terminal cancellation and failure", () => {
    const turn = {
      id: "t",
      session_id: "s",
      status: "cancelled" as const,
      started_at: "2020-01-01T00:00:00Z",
    };
    expect(
      reduceTurn(emptyTurn, 1, { type: "turn.cancelled", turn }).terminal
        ?.status,
    ).toBe("cancelled");
    expect(
      reduceTurn(emptyTurn, 1, {
        type: "turn.failed",
        turn: { ...turn, status: "failed", reason: "backend_error" },
      }).terminal?.reason,
    ).toBe("backend_error");
  });
  it("assembles multiple text deltas into one text part", () => {
    let state = reduceTurn(emptyTurn, 1, {
      type: "model.delta",
      step: 1,
      part: "text",
      text: "Hello",
    });
    state = reduceTurn(state, 2, {
      type: "model.delta",
      step: 1,
      part: "text",
      text: " world",
    });
    expect(state.steps[0].text).toBe("Hello world");
    // The authoritative message replaces the draft with one joined text part.
    state = reduceTurn(state, 3, {
      type: "model.responded",
      step: 1,
      message: {
        id: "m1",
        role: "assistant",
        author: { kind: "agent", id: "agent-1" },
        content: [
          { type: "text", text: "Hello " },
          { type: "text", text: "world!" },
        ],
      },
    });
    expect(state.steps[0].text).toBe("Hello world!");
    expect(state.steps[0].message?.content).toHaveLength(2);
  });
});
