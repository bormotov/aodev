# Proposal

## Why

Sessions already preserve inline agent configuration, but there is no durable agent record to edit or archive. A first-class agent gives future skills and scoping a stable attachment point and preserves the identity already used for transcript authorship.

## What Changes

- Add a persistent, node-agnostic Agent with an opaque ID, name, backend ID, model reference, system prompt, and optional reserved project label.
- Link each session to an agent and capture an immutable snapshot when the session is created. Existing sessions continue from their snapshots after agent edits or archival.
- Keep existing inline session creation and per-turn overrides working. Migrate stored sessions and preserve their recoverable agent IDs, configuration, and history.
- Allow internal agent archival. Reject hard deletion while any session references the agent.
- Centralize assembly of effective agent system instructions. The agent system prompt is the sole instruction source in this change. Memory recall and transcript replay remain separate prompt inputs.

## Capabilities

### New Capabilities

- `agents` covers persistent agent identity, configuration, and lifecycle.

### Modified Capabilities

- `session-storage` covers durable agent references, compatible creation, immutable snapshots, and migration.
- `agent-loop` covers effective system-prompt assembly and generation from a session snapshot.

## Impact

The Python core, SQLite and in-memory stores, and server and CLI composition paths are affected. HTTP schemas, UI, Rust, skills, roles, scoping, and inheritance are outside this change. Agent management is internal to the domain and persistence layers.
