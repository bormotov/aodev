# Design

## Context

`aodev-core` owns immutable domain records and the agent loop. `Agent` is the durable editable record; `AgentConfig` is the resolved configuration embedded in a `Session`. The loop assembles the system prompt in `_build_prompt`. Both in-memory and SQLite stores implement agent and session persistence, and SQLite currently has schema version 6 with ordered migrations and verified backups before upgrades.

See proposal.md for motivation and the specs for required behavior.

## Goals / Non-Goals

**Goals:**
- Keep durable skill records shareable across agents while keeping captured session instructions stable.
- Expose skill summaries in the initial prompt and load a single body only when requested.
- Keep the core domain and store contracts independent of SQLite details.

**Non-Goals:**
- Add external HTTP or WebUI management for skills.
- Add role-based access, inheritance, project filtering, or file import/export.
- Let skill records contain executable code or define their own tools.

## Decisions

### Separate durable skill records from session skill snapshots

Define an immutable `Skill` domain record with opaque ID, name, description, Markdown body, and optional project label. Durable `Agent` records hold an ordered set of skill IDs. The store resolves those IDs to full `Skill` values when creating a session, and `AgentConfig` carries those values as its skill snapshots. This keeps attachment many-to-many and lets skill edits affect new sessions without changing existing ones. Storing only skill IDs in a session was considered, but would make a resumed session observe later edits and violate snapshot behavior.

Add an asynchronous skill persistence protocol for creating, reading, listing, updating, and deleting skill records. Both existing store implementations support it. Updating an agent's skill IDs remains part of the existing agent update/patch path. Deleting a skill that is still attached fails with the store's conflict error; callers detach it before deletion. No name uniqueness or project-label filtering is introduced.

### Resolve attachment and snapshot atomically

For SQLite, resolve the active agent and its skill records and write the session's serialized `AgentConfig` in one immediate transaction. Store normalized agent-to-skill associations in a join table with foreign keys; do not copy the skill body into each agent record. For the in-memory store, perform the same resolution against its skill and agent maps before inserting the session.

Use a new SQLite schema version 7 migration to add the skills table and agent-skill association table. Existing agent JSON without skill IDs and existing session snapshots without skill data decode as empty sets. Follow the current ordered migration and backup policy; upgrading an existing database creates and verifies `<database>.bak-6` before migration.

### Load one captured body through a runtime tool

Add a read-only built-in `load_skill` tool to the agent runtime. The initial system instruction lists each captured skill's opaque ID, name, and description and tells the model it can request the body with that tool. The tool returns the matching body's captured value from the session configuration; it rejects IDs not attached to that session. This uses the existing tool call path and avoids placing all bodies in every prompt. The loader is runtime behavior, not a tool defined by a Skill record.

Other mechanisms, such as injecting all skill bodies into the prompt, were rejected because they defeat deferred loading. The loader must participate in the existing backend tool-mode policy; no special bypass is added for backends that do not support tool calls.

### Keep prompt text and persistence behavior explicit

Assemble skill summaries with the effective system prompt in one prompt-building path, before recalled memory and transcript history. Never include skill bodies in that initial prompt. Serialize captured skill snapshots with the session's agent configuration; missing skill data decodes to an empty tuple for backward compatibility. Keep prompt and skill body content out of INFO logs, consistent with existing message-text logging rules.

## Risks / Trade-offs

- [SQLite association rows and serialized session snapshots could diverge] → Resolve and capture both inside the same transaction, and verify foreign-key integrity in store tests.
- [A prompt can list many summaries even when bodies are deferred] → Keep summaries to the required name and description and defer bodies individually; no automatic truncation is introduced.
- [Backends with no tool support cannot load bodies on demand] → Apply existing tool-mode behavior and report the normal rejected-backend failure instead of silently including every body.
- [Skill bodies are duplicated in session snapshots] → This is the cost of immutable session behavior; migration compatibility defaults old snapshots to no skills.

## Migration Plan

1. Upgrade SQLite to schema version 7 with a skills table and agent-skill join table, using the standard verified versioned backup before migrating existing data.
2. Decode existing agent records and session snapshots as having no skills; no legacy rows require inferred skill relationships.
3. Roll back by stopping the server and restoring the verified `<database>.bak-6` with the matching pre-change code. Restoring discards writes made after the migration.

