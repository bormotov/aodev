# Tasks

## 1. Core memory contract

- [x] 1.1 Define the async memory protocol, records, source metadata, scope binding, query context and modes, list page, and memory not-found error in `aodev-core`. Verify typed query and record construction and session-originated write defaults with core tests.
- [x] 1.2 Switch `AgentLoop` to search once per turn with the resolved context and shared mode. Update test doubles for the contract. Verify scope and principal arguments, the three-record limit, read-only turns, prompt ordering, and successful and failed recall attribution in core tests.

## 2. SQLite memory adapter

- [x] 2.1 Create the versioned store and FTS5 index in `aodev-store`. Test reopen persistence, concurrent initialization, and stable adapter identity. Verify that upgrades from the shipped stub start empty and leave the session database untouched. If an actual legacy format is supported, verify system-level migration, metadata retention, and retry without duplicates against that format.
- [x] 2.2 Implement transactional add, get, update, and soft delete. Test metadata and source round trips, missing IDs, preserved creation and deletion timestamps, idempotent deletion, and default exclusion of deleted records after reopen.
- [x] 2.3 Implement scoped full-text search and paginated list, applying eligibility and deletion before sort and limit. Verify independent identity matches, project and workspace hierarchy, all-memory ordering across page boundaries, stable ties, plain-text punctuation and Unicode handling, and index consistency after updates.

## 3. Runtime composition

- [x] 3.1 Wire persistent memory into normal `run` and `chat`, including graph rebuilds, while retaining database-free ephemeral behavior. Verify the data-directory path with a session database override, rejection of a path alias, reuse across lines, and projectless recall in CLI tests.
- [x] 3.2 Wire persistent memory into regular `serve`, retain deterministic conformance memory, and report the SQLite implementation through the existing inventory field. Verify the runner uses owning workspace and stored project IDs even without a directory, uses the actual viewer's author ID, and emits the existing successful and failure event shapes.
- [x] 3.3 Update `AGENTS.md` and existing runtime documentation where it describes memory. Check that the documented data directory, ephemeral and conformance behavior, scope defaults, and read-only turns match the CLI and server tests.

## 4. Integration

- [x] 4.1 Seed a memory entry through the store contract, then verify regular CLI and HTTP turns each recall it using the same data directory across process restarts. Run the Python test and lint targets and the HTTP conformance suite against the conformance profile.
