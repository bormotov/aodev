# Managed Configuration Specification

## Purpose

Provide a durable startup configuration with predictable precedence and traceable option values.

## Requirements

### Requirement: The data directory is resolved before configuration sources

The Python application SHALL resolve its managed configuration and persistent data directories before reading configuration sources. Without an explicit bootstrap override, the managed TOML path SHALL be `aodev.toml` under the platform's user configuration directory and the default session database SHALL be `aodev.db` under the platform's user data directory. `--data-dir` SHALL take precedence over `AODEV_DATA_DIR`; either explicit bootstrap override SHALL keep the existing unified-directory behavior by placing the managed TOML and default database in that directory. With neither override, platform defaults SHALL be used independently of the working directory. These bootstrap locations SHALL be the only paths resolved before normal configuration layering.

#### Scenario: Bootstrap directory overrides

- **WHEN** the environment and CLI name different data directories
- **THEN** the managed file is read from and saved under the CLI directory
- **AND** without the CLI option the environment directory is used for both

#### Scenario: Platform defaults are independent

- **WHEN** no data directory override is supplied
- **THEN** the managed file is under the platform user configuration directory
- **AND** the default database is under the platform user data directory
- **AND** neither location depends on the startup working directory

#### Scenario: Database default follows the data directory

- **WHEN** no database path override is supplied and a data directory override is active
- **THEN** the database path is `aodev.db` under that directory

#### Scenario: Default database follows the data directory

- **WHEN** no database path override is supplied
- **THEN** the database path is `aodev.db` under the selected user data directory, or under the explicitly overridden data directory

#### Scenario: Storage override is independent

- **WHEN** the operator sets a database path outside the default or overridden data directory
- **THEN** the managed TOML path still follows the data directory

### Requirement: Configuration options resolve in source order

The application SHALL resolve each setting from code defaults, the managed file if present, each explicit `--config PATH` in order, supported `AODEV_*` environment overrides, and explicitly supplied CLI options, in increasing priority. Defaults SHALL be defined in code for every setting. External data SHALL default to unset.

#### Scenario: Partial files and runtime overrides compose

- **WHEN** the managed file sets the host and port, the first explicit file changes the host, and the second changes the port
- **AND** the environment changes the host and the CLI supplies a different port
- **THEN** the effective host comes from the environment and the effective port comes from the CLI
- **AND** settings omitted from a later layer retain their prior values

#### Scenario: Explicit false and empty values override

- **WHEN** a later source supplies a valid false value or empty collection
- **THEN** that value overrides the earlier value

#### Scenario: First startup needs no user file

- **WHEN** regular server startup has no arguments, no configuration environment overrides, and no managed file
- **THEN** the server starts from code defaults without depending on an external model or provider

#### Scenario: A required file cannot be loaded

- **WHEN** any explicit config file is missing, unreadable, or malformed, or an existing managed file is unreadable or malformed
- **THEN** startup reports the failed source and exits with status 2 before serving or changing the managed store

### Requirement: Resolved settings retain their source

The effective configuration SHALL retain a source identity for every option, including the particular file, environment variable, or CLI option when applicable. The highest-priority source explicitly supplying an option SHALL own its provenance, even when its value is equal to the previous value. Runtime availability SHALL remain separate from option provenance.

#### Scenario: Equal values update provenance

- **WHEN** two explicit files set the same value for an option
- **THEN** the resolved value records the second file as its source
- **AND** the equal assignment produces no value-change log record

### Requirement: Regular server startup saves the file-layer result

After resolving and validating startup configuration, regular server startup SHALL save the merged defaults, managed file, and explicit file layers, including preserved unrecognized content and disabled backend seeds. It SHALL exclude environment and CLI overrides, resolved credentials, and runtime component availability. The managed file SHALL use the explicit-file TOML schema and start with a comment warning that the system rewrites it and manual edits may be lost.

#### Scenario: File inputs survive a restart

- **WHEN** an explicit file sets a port and environment or CLI options override it for that run
- **THEN** the server uses the runtime override
- **AND** a subsequent run without the file or runtime overrides uses the persisted file value

#### Scenario: Saving is suppressed

- **WHEN** `--config-no-save` is supplied
- **THEN** the usual sources are read and applied without adding backend seeds
- **AND** no managed file or backup is created, replaced, or rotated

#### Scenario: Conformance and read-only CLI startup

- **WHEN** startup is in conformance mode or uses a read-only CLI path
- **THEN** it adds no backend seeds and leaves the managed file and its backups untouched

#### Scenario: Unsupported data survives normalization

- **WHEN** regular serve saves a merged file layer containing an unsupported backend or unrecognized options
- **THEN** the managed file retains those values under normal source precedence
- **AND** the explicit files remain untouched

#### Scenario: Seeding an existing managed file

- **WHEN** regular serve adds a missing kind to an existing managed file
- **THEN** the seed participates in the same atomic publication, revision and backup rules as other startup changes
- **AND** an identical restart creates no write or backup

### Requirement: Managed updates are atomic and retain ten previous versions

The application SHALL publish a changed managed file atomically and preserve the previous version before replacement. It SHALL retain the ten most recent previous versions. Equal serialized content SHALL produce no write or backup. Explicit config files SHALL remain untouched.

#### Scenario: First save and unchanged restart

- **WHEN** the managed file is first created
- **THEN** no backup is made
- **AND** an identical restart leaves the file and backup set untouched

#### Scenario: An update exceeds backup retention

- **WHEN** a changed managed file is saved and ten backups already exist
- **THEN** the previous managed version is backed up and the oldest backup is removed

#### Scenario: Saving fails before publication

- **WHEN** the previous version cannot be backed up or the new version cannot be published
- **THEN** startup reports a persistence error and exits with status 2
- **AND** the last valid managed file remains intact

#### Scenario: Explicit source aliases the managed destination

- **WHEN** an explicit source names the managed destination and saving is enabled
- **THEN** startup reports the conflicting paths before modifying either file

### Requirement: Configured path errors identify the path and required access
The application SHALL report filesystem path failures with the configured path, the access that failed, and a concrete recovery step. Optional Skill catalog roots SHALL remain skippable, but their logs SHALL include the root and filesystem reason.

#### Scenario: Database path cannot be written
- **WHEN** the configured database file or its parent directory is not writable by the service account
- **THEN** startup reports the configured database path and instructs the operator to check its file and parent-directory permissions

#### Scenario: Log path cannot be written
- **WHEN** the configured log file or its parent directory cannot be created or written
- **THEN** startup reports the configured log path and required write access on the console

#### Scenario: Web directory cannot be read
- **WHEN** the configured WebUI directory is missing or cannot be read
- **THEN** startup reports the configured path and required directory access

#### Scenario: Optional Skill root is unavailable
- **WHEN** an optional configured Skill catalog root is missing or inaccessible
- **THEN** the server logs the root path and filesystem reason and continues without Skills from that root
