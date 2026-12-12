# Spec Delta

## MODIFIED Requirements

### Requirement: The data directory is resolved before configuration sources

The Python application SHALL resolve its managed configuration and persistent data directories before reading configuration sources. Without an explicit bootstrap override, the managed TOML path SHALL be `aodev.toml` under the platform's user configuration directory and the default session database SHALL be `aodev.db` under the platform's user data directory. `--data-dir` SHALL take precedence over `AODEV_DATA_DIR`; either explicit bootstrap override SHALL keep the existing unified-directory behavior by placing the managed TOML and default database in that directory. With neither override, platform defaults SHALL be used independently of the working directory. These bootstrap locations SHALL be the only paths resolved before normal configuration layering.

#### Scenario: Bootstrap directory overrides
- **WHEN** the environment and CLI name different data directories
- **THEN** the managed file and default database use the CLI directory
- **AND** without the CLI option the environment directory is used for both

#### Scenario: Platform defaults are independent
- **WHEN** no data directory override is supplied
- **THEN** the managed file is under the platform user configuration directory
- **AND** the default database is under the platform user data directory
- **AND** neither location depends on the startup working directory

#### Scenario: Database default follows the selected data directory
- **WHEN** no database path override is supplied and a data directory override is active
- **THEN** the database path is `aodev.db` under that directory

#### Scenario: Default database follows the data directory
- **WHEN** no database path override is supplied
- **THEN** the database path is `aodev.db` under the selected user data directory, or under the explicitly overridden data directory

#### Scenario: Storage override is independent
- **WHEN** the operator sets a database path outside the default or overridden data directory
- **THEN** the managed TOML path still follows the selected configuration directory
