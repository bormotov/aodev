# Spec Delta

## MODIFIED Requirements

### Requirement: The command uses the SQLite session store by default

Without further configuration, the command SHALL wire the loop with the stub inference backend, the
SQLite session store, SQLite memory and the deterministic `echo` tool, so a run works offline and
identifies itself as a stub reply. `--ephemeral` selects the in-memory session store and deterministic
stub memory, leaving no session or memory database file behind. When a configuration file exists,
the stub remains available as a configured backend and is not required to be the default selection. The normal CLI turn commands
SHALL also register the workspace tools when the effective configuration enables them.
Regular CLI turns SHALL resolve `memory.path` from the same configuration layers as the server.

#### Scenario: Default wiring

- **WHEN** `aodev run "hello"` runs with no backend configuration
- **THEN** the reply is produced by the stub inference backend
- **AND** the run requires no external service

#### Scenario: The session database is overridden

- **WHEN** `aodev run` or `aodev chat` selects a different session database in the same resolved data directory configuration
- **THEN** memory still uses the effective `memory.path`, falling back to `memory.db` in the resolved data directory when unset

#### Scenario: Ephemeral turns avoid the memory database

- **WHEN** `aodev run` or `aodev chat` runs with `--ephemeral`
- **THEN** it uses deterministic stub memory and leaves any persistent memory database untouched

#### Scenario: The CLI and server share a configured database

- **WHEN** a regular CLI turn and server startup resolve the same memory path from configuration
- **THEN** both use the entries at that location independently of their session database paths
