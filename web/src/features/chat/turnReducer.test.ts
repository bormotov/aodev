import { describe, expect, it } from "vitest";
import { emptyTurn, reduceTurn } from "./turnReducer";

describe("turn reducer", () => {
  it("keeps a server tool label and links its result", () => {
    let state = reduceTurn(emptyTurn, 1, {
      type: "tool.called",
      tool_call: {
        id: "c1",
        name: "load_skill",
        arguments: {},
        label: "python",
      },
    });
    state = reduceTurn(state, 2, {
      type: "tool.returned",
      tool_call_id: "c1",
      tool_result: "Skill instructions",
    });

    expect(state.tools[0]).toMatchObject({
      id: "c1",
      name: "load_skill",
      label: "python",
    });
    expect(state.results[0]).toMatchObject({
      id: "c1",
      result: "Skill instructions",
    });
    expect(state.order).toEqual([
      { kind: "tool", id: "c1" },
      { kind: "tool-result", toolId: "c1" },
    ]);
  });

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
      author: { kind: "agent", id: "agent-1" },
      content: [],
      message: {
        content: [
          { type: "reasoning", text: "think" },
          { type: "text", text: "complete" },
        ],
      },
    });
    // The result is stored independently of its call.
    expect(state.results.map((r) => ({ id: r.id, result: r.result }))).toEqual([
      { id: "c1", result: "ok" },
    ]);
    expect(state.tools).toMatchObject([{ id: "c1" }]);
    expect(state.steps[1].content).toEqual([{ type: "text", text: "final" }]);
    // The call keeps its call position and the result keeps its return
    // position, even though the result arrived between the two steps.
    expect(state.order).toEqual([
      { kind: "step", index: 0 },
      { kind: "tool", id: "c1" },
      { kind: "tool-result", toolId: "c1" },
      { kind: "step", index: 1 },
    ]);
  });
  it("replaces only the matching producer when authors share a step", () => {
    const caller = { kind: "agent", id: "shared" };
    const other = { kind: "future", id: "shared" };
    const executor = { kind: "tool", id: "echo" };
    const diagnostic = { kind: "tool", id: "native-executor" };
    const delta = {
      type: "model.delta",
      step: 1,
      part: "text",
      text: "caller draft",
      author: caller,
    } as const;
    // A resumed stream can start at a delta, with no preceding request.
    let state = reduceTurn(emptyTurn, 8, delta);
    expect(reduceTurn(state, 8, delta)).toBe(state);
    state = reduceTurn(state, 9, {
      type: "tool.called",
      author: caller,
      tool_author: executor,
      tool_call: { id: "c1", name: "echo" },
    });
    state = reduceTurn(state, 10, {
      ...delta,
      part: "reasoning",
      text: "other draft",
      author: other,
    });
    state = reduceTurn(state, 11, {
      type: "tool.returned",
      author: diagnostic,
      tool_call_id: "c1",
      tool_result: "diagnostic",
    });
    state = reduceTurn(state, 12, {
      type: "model.responded",
      step: 1,
      author: caller,
      message: {
        id: "m1",
        role: "assistant",
        author: caller,
        content: [{ type: "text", text: "caller response" }],
      },
    });
    expect(state.steps).toMatchObject([
      {
        step: 1,
        author: caller,
        message: { content: [{ type: "text", text: "caller response" }] },
      },
      {
        step: 1,
        author: other,
        content: [{ type: "reasoning", text: "other draft" }],
      },
    ]);
    expect(state.tools).toMatchObject([
      {
        id: "c1",
        caller,
        executor,
      },
    ]);
    expect(state.results).toEqual([
      { id: "c1", result: "diagnostic", author: diagnostic },
    ]);
    expect(state.order).toEqual([
      { kind: "step", index: 0 },
      { kind: "tool", id: "c1" },
      { kind: "step", index: 1 },
      { kind: "tool-result", toolId: "c1" },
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
  it("joins adjacent deltas without crossing reasoning boundaries", () => {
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
      text: " world\n\n",
    });
    state = reduceTurn(state, 3, {
      type: "model.delta",
      step: 1,
      part: "reasoning",
      text: "thinking",
    });
    state = reduceTurn(state, 4, {
      type: "model.delta",
      step: 1,
      part: "text",
      text: " next ",
    });
    expect(state.steps[0].content).toEqual([
      { type: "text", text: "Hello world\n\n" },
      { type: "reasoning", text: "thinking" },
      { type: "text", text: " next " },
    ]);
    state = reduceTurn(state, 5, {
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
    expect(state.steps).toHaveLength(1);
    expect(state.steps[0].content).toEqual([]);
    expect(state.steps[0].message?.content).toEqual([
      { type: "text", text: "Hello " },
      { type: "text", text: "world!" },
    ]);
  });
  it("keeps a result without a matching call as a standalone row", () => {
    const state = reduceTurn(emptyTurn, 1, {
      type: "tool.returned",
      tool_call_id: "orphan",
      tool_result: "no call ever made",
    });
    expect(state.tools).toEqual([]);
    expect(state.results).toEqual([
      { id: "orphan", result: "no call ever made" },
    ]);
    expect(state.order).toEqual([{ kind: "tool-result", toolId: "orphan" }]);
  });
  it("places a late result after intervening steps and keeps call association", () => {
    let state = reduceTurn(emptyTurn, 1, {
      type: "tool.called",
      tool_call: { id: "c1", name: "exec" },
    });
    state = reduceTurn(state, 2, {
      type: "model.delta",
      step: 2,
      part: "text",
      text: "intervening text",
    });
    state = reduceTurn(state, 3, {
      type: "tool.returned",
      tool_call_id: "c1",
      tool_result: "legacy fallback",
      message: {
        id: "result-1",
        role: "tool",
        author: { kind: "tool", id: "exec" },
        tool_call_id: "c1",
        content: [{ type: "text", text: "done" }, { type: "future" }],
      },
    });
    expect(state.results).toMatchObject([
      {
        id: "c1",
        result: "done",
        message: { id: "result-1", tool_call_id: "c1" },
      },
    ]);
    expect(state.order).toEqual([
      { kind: "tool", id: "c1" },
      { kind: "step", index: 0 },
      { kind: "tool-result", toolId: "c1" },
    ]);
  });
});
