# Design

## Context

`aodev_core.domain.AgentConfig` already serves as the session snapshot and the effective turn configuration. SQLite stores snapshots as JSON beside the identity field used by the store's list filter. The CLI graph and HTTP creation handler construct these snapshots independently, usually with the identity `agent-1`. The HTTP turn runner derives overrides from the stored snapshot. Backend instances own their model selection, and the loop already assembles the message sequence in `_build_prompt`.

## Goals / Non-Goals

Keep agent identity separate from mutable settings, allow the same persistence implementation to enforce agent and session invariants, and retain the v1 representation and transcript identity. The design scope ends at internal agent management and backend/model binding through the existing backend registry. Provider-specific model loading, model routing, and prompt sources beyond those described in the proposal stay outside scope.

## Decisions

### Record, snapshot, and effective turn settings

Add an immutable domain `Agent` record with internal lifecycle state and immutable configuration values. Retain `AgentConfig` as the snapshot representation where possible, including the existing `max_steps` policy, and add the captured model reference. Keep the session link immutable and derive assistant identity from that link or its preserved legacy projection. Resolve an explicitly selected agent, check its state, and write the link and snapshot in one store operation. Agent edits replace the record by ID. A live lookup on every turn would make edits retroactive and resumed execution dependent on the record's latest configuration.

### Shared persistence and inline compatibility

Add a store-agnostic async agent lifecycle interface in core and implement it on the existing SQLite and in-memory store implementations. Back the link with SQLite referential integrity, enforce its presence after backfill, and use a write transaction for reference creation, archival, and deletion checks. Mirror the guarantees in memory with operations that perform the check and mutation together. Keep the existing session creation signature for inline callers and add an internal by-ID creation path. Separate storage would require coordination across stores to prevent dangling links.

Have CLI and HTTP composition share the compatibility defaults and model-resolution rules while preserving their current input validation and output mapping. Inline creation seeds the implicit agent once and overlays incoming values onto the new session snapshot. An existing record's configuration stays stable across inline requests. The reserved initial identity is `agent-1`. If it is archived, persist and reuse an active successor for this path, creating it and the session atomically. This keeps inline creation available and leaves existing histories and filters keyed by the old ID.

### Model binding and overrides

Treat the model as a backend-specific reference within the configured backend ID. Resolve it from startup metadata, such as an Ollama model name or a llama.cpp model source. Supply that metadata to session creation so resolving and capturing a selected agent needs no provider call inside the transaction. For backends with only a provider default or a reporting label, use the backend-default marker. Capture a concrete binding at new session creation when configuration identifies one. Existing inline HTTP requests may reference an unconfigured backend, so retain that validation timing and use the default marker when no binding can be resolved. A legacy snapshot also uses that marker because its historical model selection cannot be reconstructed from today's configuration.

Use the registered backend instance if its binding matches a concrete captured binding. If the binding no longer matches, surface the existing backend failure path and error vocabulary. This preserves the snapshot without loading or caching extra providers. The default marker continues to use the selected backend's default. An explicit override to a different backend uses that backend's binding for that turn. A step-only override or a redundant override to the same backend retains the snapshot model. Neither override mutates storage or changes the assistant author.

### One system instruction assembly point

Use one core path to derive the effective system instructions from the turn's captured `system_prompt`. Compose the backend message sequence there or through the existing `_build_prompt` caller for both client and native generation. Preserve the existing conditional memory message, replay order, and filtering of transcript-only data. The existing agent-loop requirement combines these inputs, so its delta explicitly preserves memory recall and replay while naming the agent prompt as the sole source of agent instructions.

## Risks / Trade-offs

- Legacy sessions can share an agent ID across different inline configurations. Seed one record per recoverable ID from a deterministic representative, ordered by earliest creation time and session ID, and retain each original snapshot independently. This avoids assigning new IDs to existing authors or changing list filters.
- Some legacy snapshots have no recoverable agent identity. Use a reserved recovery record for the internal link when needed and preserve the existing absent-snapshot representation and turn fallback. Prior unknown authors remain unknown, including on a direct upgrade from before author backfill.
- A pinned model may be unavailable after a backend is reconfigured. Use the existing turn failure behavior in that case. Sessions whose snapshots carry the backend-default marker still follow the configured provider default.
- Agent prompts and model sources may contain sensitive text or machine-local paths. Apply existing database permissions and log redaction. Keep the reserved project label and model reference out of v1 serialization.

## Migration Plan

1. On SQLite open, use the existing verified online backup mechanism and preserve an existing backup. The expected upgrade from schema 5 produces `<database>.bak-5`; an older supported schema uses its own starting version.
2. Add the agents table and session reference in the next ordered migration. Backfill the link and seed the agent records in the upgrade transaction. Keep the legacy snapshot intact and derive missing-model behavior when decoding it. Ensure prior author backfill interprets the original snapshots before any legacy fallback is introduced.
3. Before committing, verify every stored session has a valid reference. Preserve IDs, timestamps, stored configuration, messages, turns, and their relationship to the session. Leave the original database and schema version intact on failure.
4. To roll back, stop the application and restore the verified backup with the corresponding older code. This discards database writes made after the backup.
