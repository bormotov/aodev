# Design

## Context

See [the proposal](proposal.md) for motivation. The Python loop assigns stored assistant authors from the turn agent and resolves tool authors through the registry. Native mode can emit several assistant segments around callbacks and already attributes synthesized diagnostics to the native executor. The runner finalizes a durable `Turn` and separately publishes its terminal SSE event. The WebUI reducer currently indexes assistant drafts by step alone.

## Goals / Non-Goals

- Resolve attribution where the producer or responsible runtime component is known, and carry it through replay and durable turn reads.
- Keep participant discovery, transcript ordering, request validation, and native diagnostic continuation as they work today. The design covers producer identity and leaves tool result status modeling for a follow-up.

## Decisions

1. **Carry explicit identities from core to the wire.** Reuse the message `Author` schema in the JSON schemas and OpenAPI. Require `author` conditionally for the five producer events. Keep `tool_author` optional for lookup misses and `source` optional for legacy failed turns and other statuses. Construct request and delta authors with the turn's agent identity in client and native modes. Derive response and return authors from their stored messages to guarantee equality at serialization. Deriving early authors from the session participant list would fail for interleaved producers, and inheriting an earlier event's author would fail after a resume. Schema validation covers shape and presence. Tests enforce equality across the event, message, and history.

2. **Resolve the executor before emitting the call.** Thread the identity of the registry entry used for execution through `tool.called`, its ordinary result, and any terminal invocation failure. A lookup miss can still produce a call event with the caller's identity and an absent executor. Client mode keeps its terminal `tool_error` for lookup and invocation failures. Native mode keeps its existing continuation through a synthesized diagnostic, whose return event and stored message identify the native executor. Copying the call event's `tool_author` onto every return would misattribute those diagnostics.

3. **Finalize failure identity with the turn.** Use the source defined in the HTTP contract's failure reason table for every newly finalized failure. A runtime source has kind `runtime` and a stable opaque id independent of the node, process, and restart count. Assign it at the failure site so a store error can identify its store and a generic runner exception can identify the runner even when both use `storage_error`. A tool lookup failure identifies the registry, while a persisted client diagnostic keeps its executor author. Write the source with the terminal status through the guarded finalization in both stores. Startup reconciliation passes the runner's identity to the operation that marks orphaned turns failed. Use the recorded outcome for both source fields in terminal SSE when a stream is available, and for subsequent turn reads.

4. **Keep ordered draft blocks with producer-aware lookup.** Key assistant drafts by `(kind, id, step)` and preserve stream order and event-id deduplication. Record the tool caller and executor on the call draft and the result author separately, linked by call id. A response replaces only the matching draft. For older v1 streams, reconcile the unattributed draft for the same step when the embedded author becomes known. Use the existing rendering and terminal transcript refresh paths. Grouping all blocks by author would reorder tool activity relative to model output.

5. **Exercise attribution with deterministic turns.** Keep `/tool echo ...`, `/fail`, and `/think ...` as fixtures for successful tools, backend failure, and reasoning. The conformance-only `fail` tool exercises invocation failure after successful lookup so the test can compare the terminal source to the advertised executor identity. Use deterministic step exhaustion for runtime verification through the HTTP entry point and focused failure injection for paths that require storage errors, event caps, or lifecycle transitions.

## Risks / Trade-offs

- Native errors can yield an executor diagnostic with an author distinct from the called tool. Preserve both identities and check call linkage in regression tests.
- Some older failed turns have no recorded source. Keep those fields empty to avoid reconstructing identities from error text or current configuration.
- Repeated or interleaved events can duplicate or replace draft content if keyed only by step. Test same-step events across distinct identities and replay after a disconnect.

## Migration Plan

Add an ordered SQLite migration for the nullable turn source kind and id using the existing migration transaction and verified pre-upgrade backup. Deploy the server with regenerated DTOs and deploy the WebUI with regenerated OpenAPI types. Existing v1 clients can ignore the additional fields, and the new UI retains its legacy stream fallback. For rollback, stop the server and restore the versioned backup with matching older code. Restoring that snapshot discards writes made after the upgrade.

The existing source columns also hold runtime identities. Startup reconciliation writes them for turns it newly marks failed. Earlier failed records keep the source already recorded with them.

## Open Questions

Should a follow-up represent non-fatal tool errors as an explicit result status on tool messages?
