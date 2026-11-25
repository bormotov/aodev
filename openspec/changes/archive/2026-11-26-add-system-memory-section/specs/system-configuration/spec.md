# Spec Delta

## ADDED Requirements

### Requirement: Memory database location is a managed startup option

Regular Python servers SHALL expose `["memory", "path"]` in the effective configuration snapshot with its winning source. The default SHALL be `memory.db` in the resolved data directory. Managed PATCH SHALL accept `memory.path` as an absolute filesystem path or null for removal and apply the existing revision, validation, precedence, backup, pending-value, and restart rules. `AODEV_MEMORY_PATH` SHALL override file layers.

#### Scenario: Stage a different location

- **WHEN** the client saves a valid memory path with the current managed revision
- **THEN** the configuration API reports the stored change and running location according to the existing pending and override rules
- **AND** the running store keeps serving the same entries from the same file until restart

#### Scenario: Return to the default

- **WHEN** the user removes the managed path and the server restarts without another source specifying it
- **THEN** the service uses `memory.db` in the resolved data directory

#### Scenario: Reject an invalid path

- **WHEN** a client supplies an empty or relative path, a path with an embedded NUL, a directory, or a path that aliases the effective session database
- **THEN** PATCH returns `400 validation_error` for `memory.path` and leaves the managed file and backups intact
- **AND** a regular runtime fails startup if its effective configuration has such a path
