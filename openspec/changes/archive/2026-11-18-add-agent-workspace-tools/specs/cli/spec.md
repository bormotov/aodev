# Spec Delta

## MODIFIED Requirements

### Requirement: The command uses the SQLite session store by default

Without further configuration, the command SHALL wire the loop with the stub inference backend, the
SQLite session store, the stub memory and the deterministic `echo` tool, so a run works offline and
identifies itself as a stub reply. `--ephemeral` selects the in-memory session store instead, which
leaves no database file behind. When a configuration file exists, the stub remains available as a
configured backend and is not required to be the default selection. The normal CLI turn commands
SHALL also register the workspace tools when the selected config enables them.

#### Scenario: Default wiring

- **WHEN** `aodev run "hello"` runs with no backend configuration
- **THEN** the reply is produced by the stub inference backend
- **AND** the run requires no external service
