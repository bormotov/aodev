# Design

## Context

The llama.cpp worker reads `choices[0].delta`. Its current per-delta conversion assumes arguments are a mapping and silently skips conversion errors. Visible Gemma 4 call frames take the normal `content` path. `AgentLoop` already collects a completed response before dispatch, persists calls and results, and supplies history to the next completion.

## Goals / Non-Goals

**Goals** are to produce complete typed calls from the observed response formats and verify that an actual adapter turn receives its tool result.

**Scope** is the Python llama.cpp adapter and its integration with the existing agent loop.

## Decisions

1. Keep format handling at the adapter boundary. Assemble structured deltas by provider index, retaining their IDs and collecting name and JSON argument fragments. Accept the existing full-object form. Validate the complete set before emitting calls and then emit the terminal chunk. Keep ordinary text streaming and propagate typed `BackendError` from the worker as `bad_response` for malformed input.
2. Enable Gemma 4 frame decoding only when the loaded model/template is identified as compatible and the request advertises tools. Use the selected template and the installed model's grammar as the reference, including argument quoting and escaping. Buffer possible frame prefixes across chunks and bound pending frame data. A parser in the agent loop would lose the backend and template context that distinguishes these frames from normal assistant content.
3. Give structured output precedence when both representations describe the same ordered calls. Compare normalized names and arguments when a frame lacks an ID. Preserve repeated identical calls within one representation. Treat conflicting dual representations as ambiguous. Decode framed calls only from model output produced in the current completion. The existing registry and tool validation remain the dispatch boundary.
4. Verify the outbound request using the selected template, including the assistant call history, tool role result and association by call ID. Retain the existing domain messages and change wire serialization in the adapter where the selected template requires it.

## Risks / Trade-offs

- Some replies contain JSON or discuss protocol markers → restrict frame handling to supported templates and tool-enabled requests, and verify unframed and ordinary text cases.
- Cancellation or truncation can leave an unfinished call → discard pending calls on cancellation and surface malformed terminal responses before any tool in that completion executes.
- A real model may choose to answer without a tool → use deterministic streams for regression coverage and run a separate configured Gemma 4 smoke test to confirm the actual template round trip.

## Migration Plan

Deploy the adapter update with the existing `supports_tools` setting. New completions use the updated decoder. Stored transcripts remain readable as recorded.
