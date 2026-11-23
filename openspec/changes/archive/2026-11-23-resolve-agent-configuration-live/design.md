# Design

## Context

See proposal.md for motivation and the spec deltas for observable behavior. Sessions currently contain both `agent_ref` and a serialized `agent` configuration, while the agent and Skill tables hold editable current state. The turn runner reads a session once before starting the loop, which can provide a stable per-turn configuration boundary. SQLite schema version 7 already has durable agent and Skill records and makes a verified, exclusive `<database>.bak-<version>` backup before upgrading.

## Goals / Non-Goals

**Goals:**

- Make the durable agent and its current Skill attachments the sole source for configuration used by new turns and session responses.
- Keep a turn's resolved settings stable after it starts.
- Remove the session configuration copy in a transactional schema migration.
- Update all public defaults and generated contract artifacts to 100 steps.

**Non-Goals:**

- Per-session settings, configuration history, or a cache of resolved agent values.
- Changes to message authorship, history ordering, or turn records.

## Decisions

1. **Resolve configuration through the session's durable `agent_ref`.** Store interfaces should return a session with the current `AgentConfig` resolved from its referenced agent and ordered Skill links. Turn startup already obtains one session before invoking the loop, so that object is the turn's immutable-in-practice configuration snapshot. Subsequent agent or Skill edits affect subsequent reads and turns. The alternative—resolving fields independently during generation—could mix settings if an edit occurs mid-turn.

2. **Use the existing agent row as the migration authority.** Schema version 6 migration has already reconciled recoverable snapshots into durable agent records, selecting the earliest recoverable configuration for a shared legacy ID; records may since have been edited. Version 8 keeps those current durable records and references. It drops the serialized `agent` column transactionally while retaining `agent_ref`, session metadata, and the legacy `agent_id` value used by historical filtering. This avoids rebuilding the session table and disturbing message and turn foreign keys. The alternative—re-seeding agents from each session—would overwrite current agent edits and perpetuate the conflicting-snapshot model.

3. **Use one start-of-turn read for the full configuration.** Session reads resolve agent settings and ordered current Skill values together. The turn runner passes this resolved value into the loop, and Skill-body loading for that turn uses those same values. Session API responses use a fresh resolution on each request. No cache is introduced; the store's normal transaction/read boundary provides a consistent view.

4. **Raise the default centrally and at contract boundaries.** Set domain, composition, CLI, HTTP request/schema, and persistence fallback defaults to 100; regenerate generated DTOs and update examples, documentation, and tests. Explicit configured values continue to take precedence. This avoids a mismatch where API-created agents get 100 but CLI-created or legacy-resolved agents silently use 8.

5. **Keep response shape stable while changing meaning.** The existing `agent` field remains the resolved agent object and `agent_id` remains the durable reference. Update its documentation and Skill descriptions to state that values are current at read time rather than captured at session creation. This avoids adding a new versioned field for the same information, consistent with the repository's stated no-external-v1-clients assumption.

## Risks / Trade-offs

- [A shared legacy agent ID can have different serialized session configurations] → Keep the durable agent row produced by the existing migration as authoritative; do not use individual session copies to override it during version 8.
- [Older records may have missing or unrecoverable agent references] → Preserve their reference where possible and use the established internal recovery agent; return unavailable configuration when resolution is impossible.
- [A session read and subsequent agent edit can race] → Each read resolves a coherent configuration once; turn startup retains that returned value for the full turn.
- [Restoring a pre-upgrade database loses writes made after migration] → Use the verified version-7 backup and matching version-7 code as the documented rollback pair.
- [Raising the default allows longer turns and may increase work] → Keep explicit `max_steps` limits supported and expose the effective current value in API/UI details.

## Migration Plan

1. Add ordered SQLite schema version 8. Before migration, create and verify the existing `<database>.bak-7` backup; do not overwrite an existing backup.
2. In the migration transaction, drop `sessions.agent` while retaining IDs, `agent_ref`, legacy `agent_id`, title, timestamps, indexes and foreign-key behavior; verify every session reference resolves before commit.
3. Make in-memory and SQLite session creation store only the agent reference. Make session get/list resolution read the current durable agent and ordered Skill values.
4. Resolve once when starting a turn and use that result throughout generation and on-demand Skill loading. Update the session/API mappers and WebUI details to display current values.
5. Update OpenAPI, shared schemas/examples, conformance checks, generated models, CLI/server/domain defaults, docs and repository guidance to use the 100-step default.

To roll back, stop the server and restore the verified `<database>.bak-7` with matching schema-version-7 code. Restoration discards writes made after migration. Migration failure must leave the original version-7 schema and data intact.
