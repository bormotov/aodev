# Design

## Context

See `proposal.md` for motivation. The inference stream exposes `TextDelta`, `ReasoningDelta`, tool-call chunks, and a final `Done` chunk. The agent loop currently converts every text/reasoning delta into a turn event, while `Done` carries final usage and model metadata. Session history and the turn event stream are persisted separately from provider output.

## Goals / Non-Goals

**Goals:**
- Keep the client event stream free of empty no-op deltas.
- Retain provider chunks and response accounting needed to investigate backend behavior, including empty reasoning chunks.
- Keep aggregation, tool execution, and terminal event behavior unchanged.

**Non-Goals:**
- Filter nonempty reasoning or text.
- Change provider-specific parsing or the public event schema.
- Persist sensitive prompt, credential, or raw provider payload content beyond the existing diagnostic policy.

## Decisions

- Apply no-op filtering at the shared turn event boundary, after the backend chunk has been captured for diagnostics and before constructing a public `ModelDelta`. Provider-specific adapters should not silently discard empty chunks because that would lose evidence about provider behavior.
- Treat a content delta as publishable only when its text is nonempty. Do not let filtering interfere with `Done`, usage, model identity, finish reason, tool calls, or aggregation.
- Keep diagnostic persistence distinct from the user-facing event log. If the current store has no provider-chunk diagnostic record, add a bounded, redacted record sufficient to retain chunk kind and metadata; do not store secrets or unbounded raw payloads. Usage remains in the normal completion/response record.
- Add focused core and storage tests for empty chunks, mixed empty/nonempty streams, and usage-bearing responses; retain existing ordering and tool-call behavior.

## Risks / Trade-offs

- [Diagnostic capture could duplicate or expose provider data] → Persist only bounded, redacted chunk data and follow existing logging redaction constraints.
- [A filter at the wrong layer could drop accounting or alter aggregation] → Filter only creation of public content events; continue feeding every backend chunk to the accumulator and diagnostic recorder.

## Migration Plan

No database schema migration is needed if existing turn response records can hold the required bounded diagnostics; otherwise introduce an additive schema migration with the established backup and rollback procedure. Existing clients remain compatible because the event schema is unchanged and empty events are removed.
