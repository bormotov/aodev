# Design

## Context

Core already has SessionParticipant, Session.compaction, response Usage and Turn. The HTTP runner admits input with a running record, emits transient SSE and can persist a continuation with captured role settings. CLI run and chat pass IDs directly to the loop. The event schema already supports turn_id. Message history has a narrower interruption reference. See proposal.md for scope.

## Goals / Non-Goals

Make each run traceable and each participant's context independently addressable while preserving provider input, retry behavior and public lifecycle semantics. Keep membership fixed. Preserve existing one-off approval behavior. Reusable approvals are planned in `add-reusable-tool-approvals`.

## Decisions

### Key context by membership

Use a core participant state value and store operations keyed by (session_id, participant_id), validated against membership. Agent IDs would mix separate chats. Keep title, panel, project, lineage and transcript on Session. Read the current actor's checkpoint when building the participant view and publish replacements with the command success event under the existing session reservation. Preserve transcript positions, memory coverage and branch prefix rules. Initialize branches from the applicable prefix with independent state.

Retain raw usage on responses. Accumulate known provider counts once per completed model step for that actor, including intermediate tool steps. Keep missing counts unknown. Store the latest context measurement separately using existing units and participant view. Use committed step identity to prevent duplicate updates on resume. Use the same ownership key for reusable prompt state within existing model and backend validity boundaries. Keep volatile handles volatile and preserve provider serialization and normal invalidation.

### Extend one execution record

Use the existing Turn and store lifecycle for HTTP, CLI and admitted branch and worker runs. A second run table would split cancellation and history. Capture the agent membership, resolved backend, effective model identity when known, active deduplicated role IDs and resolved role values from the same resolution used for execution. Keep snapshots internal. Never store credentials or prompt bodies in them. Capture at admission where resolved, completing missing execution metadata before first use or upon provider identification. Allow unknown model for early failure or opaque backend defaults. Resume the same snapshot under current runtime restrictions. A branch answer gets its own turn under branch role rules.

Use atomic admission with the input where applicable. Pass the ID explicitly through the loop, message codecs, continuation, event producers and output serializers. Inferring from the current active session could mislabel delayed output. Include admitted human input without changing its participant. Preserve inherited links as origin metadata without copying turns or granting access to parent resources. Keep autonomous session notifications and standalone commands outside execution attribution. Extend closed response schemas where needed, retaining strict requests and existing SSE expiry.

### Finalize by turn identity

Retain session-wide uniqueness in the store and runner. Condition terminal writes on the matching running ID, release only its reservation and publish the winning outcome after commit. Keep repetition message and failure atomic. Distinguish interrupted work from suspended user input and recoverable queued work using existing durable records. Reuse startup recovery and server_restarted for orphans. CLI cleanup finalizes its own run without sweeping live HTTP work.

## Risks / Trade-offs

- Metadata could affect cache hits. Compare provider requests and cache reuse against identical pre-change inputs, including compacted and tool histories.
- Retry or restart could duplicate usage or release another turn. Exercise concurrent cancellation, continuation replay and store reopen with stable IDs.
- Older history lacks reliable run boundaries. Nullable storage and omitted response fields preserve that uncertainty.

## Migration Plan

Implement in-memory parity and an ordered SQLite session migration after membership creation. Verify the WAL-consistent versioned backup, then transactionally move checkpoint data and any existing context values to the unique agent membership, add nullable turn metadata and message links and retain existing indexes and continuations. Fail on ambiguous ownership. Preserve historical turns, usage and interruption references without inferring links or recomputing totals. Check reopen and recovery on disposable fixtures. Deploy compatible schemas and generated clients with the server. Roll back by stopping writers and restoring the verified backup with matching older code, accounting for writes since backup.
