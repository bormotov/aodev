# Design

## Context

`aodev-core` owns the current two-method memory protocol and the session project labeling helper. Both regular CLI and HTTP composition instantiate `StubMemory`, which echoes a search and discards writes. The agent loop already reads memory once after persisting user input. The session SQLite schema has no memory table or legacy memory migration. See [proposal.md](proposal.md) for the motivation.

## Goals / Non-Goals

Keep adapter calls, records, context, and errors usable without a database driver in core. Let regular CLI and HTTP turns use the same persistent memory and maintain the existing turn, event, and transcript boundaries. The [proposal](proposal.md) defines the feature exclusions. This design also leaves backend selection in the composition layer.

## Decisions

### Keep the record and query contract in core

Replace the internal recall and remember methods with asynchronous add, get, search, update, delete, and list. Define typed records, query context and mode, write inputs, and a memory not-found error. Keep the stable adapter author identity used by turn events. Treat resource cleanup as a composition concern so adapters can manage connection lifetimes without putting SQLite details in the six operations. Keep session-derived provenance and default binding in the core write helper.

Represent scope as a typed metadata value with one kind and, for workspace, project, agent or user, one opaque binding ID. Keep the free-form JSON object alongside it so arbitrary keys cannot change matching. Keep the source agent and session separate from the binding so a fact authored in a project can still be scoped to a user. Matching uses equality by kind. Project membership is resolved into a project ID and its owning workspace ID before calling memory, so the adapter needs no dependency on the session or project store.

### Resolve context from durable turn identities

Use the stored project association and the project's recorded workspace even when its directory is missing. For projectless sessions, take the active configured workspace identity that the runtime already resolves. Don't derive project membership from the directory-based Skill context, which can be empty when an owning root is unavailable. Use the resolved turn agent ID and persisted user message author ID. This yields the implicit local human for CLI turns and the resolved viewer for HTTP turns.

Use one internal runtime default of relevant mode across sessions. In relevant mode, search filters out unrelated bindings and preserves the underlying match order. In all-memory mode, rank project matches first, then matching workspace, agent and user bindings, then the remaining entries. System entries participate in both modes and share the final group in all-memory mode, preserving the former ordering between global and unrelated entries. Use the same groups for all-memory list, ordered by update time within a group. The widened mode is for trusted internal callers.

### Store records and the text index in one SQLite database

Keep records and their FTS5 index in `<resolved-data-dir>/memory.db`. Use `aiosqlite` and the store package's existing transaction and schema-version conventions. Session database overrides such as `--db` select session storage only. The separate file keeps memory's schema, lifecycle and upgrades independent of session storage. Reject a session database override that aliases the memory file before either store opens it.

Store IDs, provenance, binding kind and ID, UTC timestamps, and a nullable deletion timestamp in the record table alongside serialized free-form metadata. Index text with FTS5 and commit record and index changes in the same transaction. Keep deleted content indexed for explicit reads that include it. Apply deletion and scope predicates before sorting and limiting. Generate a bound full-text expression from plain-text tokens, treat tokens as alternatives, and handle input with no tokens as an empty search. Use FTS relevance with an ID tie-break. Use keyset pagination for list with the context group, update time, and ID as ordering keys where applicable.

### Own one adapter per CLI command or server process

Have the entry points pass a memory adapter to shared composition, then inject that same adapter into the CLI graph and HTTP runner. In particular, rebuilding the graph for another `chat` line must reuse the adapter. Ephemeral CLI, conformance, and explicitly stubbed tests retain the deterministic echo. Use the existing inventory `sqlite` value for the regular server and retain current event mapping, including zero-record recall and attribution on storage failures.

## Risks / Trade-offs

- Different SQLite builds can ship different extension support. Check for FTS5 when opening persistent memory and report a storage error if initialization fails so the runtime does not silently fall back to the stub.
- CLI and server processes can open the same memory file concurrently. Initialize and migrate under a write transaction, use SQLite's bounded lock wait, and keep writes and their index changes atomic.
- Stored entries may contain sensitive text. Keep entry text and search terms out of INFO logs, and preserve the existing transcript boundary for recalled entries.

## Migration Plan

Initialize an independent, versioned memory schema on first regular use. The repository ships no legacy persistent memory source, so a normal upgrade creates an empty store and leaves session data alone. If an upgrade has a recognized legacy source, copy entries at system scope in a transaction, retain available IDs, timestamps, provenance and metadata, preserve old project labels as historical metadata, and record completion with the destination writes. Leave the legacy source intact and avoid scanning unrelated files or session messages for facts.

Rolling back to the version with stub memory leaves `memory.db` in place for a later upgrade. Use a verified SQLite backup before any migration that changes an existing memory database.
