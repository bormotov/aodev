# Proposal

## Why

Sessions currently preserve a copy of an agent's settings and attached Skills, so edits to the agent do not reach existing conversations. Making the referenced agent the source of truth lets users update an agent once and have existing sessions use those settings on their next turn.

## What Changes

- **BREAKING** Store sessions as references to agents without copied configuration; migrate existing sessions to their referenced agent records while preserving session history and identity.
- Resolve the current agent configuration and attached Skill values when a turn begins. A running turn keeps the configuration it resolved at start; later turns see subsequent edits.
- Raise the default maximum step count from 8 to 100 for new/default configurations.
- Return the current resolved agent configuration in session representations and display it in the WebUI.
- Remove historical snapshot semantics for session configuration; do not add per-session overrides, configuration history, or caching.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `session-storage`: sessions persist an agent reference and resolve the current configuration rather than storing a snapshot; migrate existing sessions.
- `agent-loop`: each turn uses one current configuration resolved at turn start, including current Skill bodies and step limit.
- `api-conformance`: HTTP-only checks verify that existing sessions report current agent values and use updates on later turns.
- `cli`: continued CLI sessions resolve the current agent settings, and default maximum steps increase to 100.
- `http-api-contract`: session responses expose the current referenced agent configuration; update the default step count.
- `webui`: session details display the agent's current configuration and reflect edits on refresh or subsequent reads.

## Impact

The change affects the core session/store protocol, in-memory and SQLite stores, SQLite schema migration and backup behavior, turn startup, API schemas/OpenAPI and generated DTOs, conformance coverage, WebUI session details, defaults across the Python CLI/server and documentation. Existing stored session configuration must be reconciled into durable agent records during migration without losing history or changing message authorship.
