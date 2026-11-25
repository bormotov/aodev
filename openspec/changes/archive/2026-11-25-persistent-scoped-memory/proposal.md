# Proposal

## Why

The shipped memory adapter returns a synthetic recall result and discards writes, so a fact cannot survive a restart. Durable shared memory needs a small backend-independent interface and context-aware recall so agents can retrieve relevant facts across sessions without depending on SQLite.

## What Changes

- Define an asynchronous internal memory interface for add, get, search, update, delete, and list. Records carry plain text, timestamps, source agent and session IDs when known, scope metadata, and free-form metadata.
- Use SQLite with full-text search for regular CLI and server turns. Store memory in `memory.db` beside the default session database in the resolved data directory.
- Default to relevant recall, including system entries, the current workspace and project, and independently matching agent and user entries. An explicit all-memory query widens the candidate set and prefers entries bound to the current context. The existing session project label continues to drive project matching for new entries.
- Soft-delete entries, exclude them from reads by default, and preserve existing entries at system scope if a legacy source exists. The shipped stub has no stored entries to migrate.
- Keep automatic turn recall read-only and retain deterministic stub memory for conformance and ephemeral runs.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `memory` gains the durable storage contract, context matching and ranking, soft deletion, and legacy upgrade behavior.
- `agent-loop` passes the resolved workspace, project, agent, and user context to the memory adapter and uses the shared recall mode even for projectless sessions.
- `cli` switches normal turn commands to persistent memory and retains database-free ephemeral runs.

## Impact

The change affects Python core memory types and the agent loop, the Python store, and CLI and server composition. The existing inventory response can report SQLite using its current schema. Export and import, vectors and embeddings, consolidation, compression, and HTTP and UI features are out of scope.
