# Proposal

## Why

Clients currently infer who wrote each message from its role and the session’s agent. Persisting the producer and exposing the current viewer gives clients the data needed to render authors correctly when sessions involve tools, multiple agents, or multiple people.

## What Changes

- Record a server-assigned author on every transcript message. Authors identify the human, configured agent, or tool that produced the content. Tool identities include their source, and existing call IDs continue to link invocations to results.
- Add a participant list to session responses, derived from the configured agent and all persisted message authors. Add the protected `GET /v1/me` operation for the current viewer, with one stable implicit human identity in the local implementation.
- Back up existing SQLite databases before atomically backfilling authors. Recover historical tool identity from the linked call when the history supports it.
- Show author identity in CLI session views and exports. Regenerate WebUI API types as preparation for the separate presentation change.
- Keep accounts, access control changes, explicit membership, presence, tool-origin metadata fields, and WebUI presentation outside this change.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agent-loop` — Carry author identity through persisted user, assistant, and tool messages.
- `session-storage` — Persist authors in both stores and backfill existing SQLite history.
- `http-api-contract` — Specify additive message and session response fields, extensible participant identity, and the viewer operation.
- `http-api-server` — Resolve viewer and message authorship and derive session participants.
- `api-conformance` — Verify viewer identity, authors, participant coverage, and tool call linkage over HTTP.
- `cli` — Render and export session message authors.

## Impact

Builds on the archived `refine-message-model`, `define-http-api-contract-v1`, and `add-http-api-server` changes and the SQLite session store. Affects `api/`, Python core, store and server, generated Python and WebUI API types, and documentation. The shared contract remains node-agnostic. The Rust skeleton is outside implementation scope.
