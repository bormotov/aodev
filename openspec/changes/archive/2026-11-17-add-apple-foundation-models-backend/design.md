# Design

## Context

The loop currently counts backend calls as steps, accumulates a complete streamed response, persists its assistant message, then executes returned calls. Server composition uses `supports_tools` to filter the registry; llama.cpp also rejects tools internally. `Backend` is a strict response schema and the SDK is not currently a dependency. See proposal and delta specs for scope.

## Goals / Non-Goals

**Goals:** Preserve authoritative stored history, existing client-mode behavior, cancellation and optimistic append semantics while exposing native execution and additive discovery.

**Non-Goals:** No persistent SDK session storage, new database schema, cloud inference, or change to client-mode step accounting.

## Decisions

1. **Capabilities and affinity.** Introduce immutable capability metadata and optional conversation id on completion requests. Inventory every backend and test double, including conformance, and replace `supports_tools` filtering and adapter-specific rejection with a loop check, without silently hiding configured tools. Stateless backends ignore affinity. Alternative: adapter-only behavior would leave the loop unable to enforce tools consistently.
2. **Native event bridge.** The loop owns the executor and persistence. A bounded async event bridge lets callbacks request execution on the application event loop and lets the consumer emit ordered events while the SDK stream is active. Flush an assistant segment with its calls before persisting corresponding tool results; persist a final assistant segment on completion. Preserve expected-count checks, propagate cancellation and storage failures, and never let a callback outlive the turn. Tool failures become safe error-text results in native mode; client mode retains existing failure semantics. Alternative: collecting callbacks until stream completion loses ordering and delays execution.
3. **Budget.** Keep client mode's existing limit of backend calls. For native mode the initial call consumes one step and each attempted native call reserves one additional step before execution; the first over-budget call aborts generation with `max_steps_exceeded`, rather than returning a recoverable tool error. This defines the requested accounting without changing existing client behavior; update the public description to explain both modes additively.
4. **Cache correctness.** Cache sessions by `(backend id, conversation id)` with bounded LRU and serialize generation with a backend-wide lock. Fingerprint the entire absorbed canonical prompt-relevant history, including tool call names, arguments, IDs, results, system instructions and tool definitions; exclude per-turn memory from persistent instructions but include its effects in the absorbed representation. Compare the prefix before the newest user message and rebuild from an SDK-compatible transcript on mismatch. If equivalence cannot be established, rebuild; discard on cancellation, failure, or incomplete persistence. A no-id request uses an uncached session. This is safer than relying on message count or text alone.
5. **SDK boundary.** Isolate a pinned compatible SDK range, lazy imports, transcript conversion, snapshot validation, tool-schema conversion and errors behind an injectable module. Verify actual SDK signatures, callback thread/loop context, transcript format and availability reasons before implementation; bridge callbacks thread-safely when necessary. Export real golden transcripts and require real-SDK integration acceptance. If the SDK cannot faithfully represent history or native tool events, fail explicitly and revisit this plan rather than silently dropping data.
6. **Configuration and contract.** Add an Apple-only optional dependency and validated settings for options the installed SDK actually exposes, `max_sessions`, and documented supported tool schema subset (object primitive properties, enums and descriptions). Unsupported tools are omitted with a content-safe warning. Add optional API capabilities and error kinds before generated DTOs and web types. Map SDK errors to existing kinds when appropriate, otherwise the three new generic kinds; unknown errors map to `server_error`. Log class/status once at WARNING, text only at DEBUG.

## Risks / Trade-offs

- [SDK beta and installation constraints] → Pin a tested range, isolate the adapter, document macOS 26, Xcode, Apple Silicon and Apple Intelligence prerequisites.
- [Transcript fidelity and fingerprint drift] → Real exported golden fixtures, rebuild integration tests, conservative invalidation and content-free cache diagnostics.
- [Callbacks may cross threads or race cancellation] → Verify actual execution context and test cancellation during callbacks and lock release.
- [Native generation is serialized] → Log wait time; no parallel generation is promised.
- [Partial persisted native steps after failure] → Preserve committed messages and invalidate the SDK session; rebuild from the resulting authoritative history.

## Migration Plan

Deploy contract and generated clients additively together with updated internal backends and loop. Existing configurations need no SDK; operators opt in to the extra and backend entry. Roll back code and remove the Apple configuration; no database migration is required. Unknown optional response fields remain ignorable by v1 clients.

## Open Questions

Whether future SDK versions expose cloud models or reasoning entries, and model quality in particular languages, can be evaluated separately without expanding this change.
