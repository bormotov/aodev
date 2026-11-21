# Logging Delta

## MODIFIED Requirements

### Requirement: Defaults, environment and options have a fixed precedence

The log file SHALL default to `logs/aodev.log` and the level to `INFO`. Logging settings SHALL use the managed configuration source order, including the persisted `[logging]` settings and the existing `AODEV_LOG_FILE` and `AODEV_LOG_LEVEL` environment overrides.

#### Scenario: Option beats environment

- **WHEN** `AODEV_LOG_FILE` names one file and `--log-file` names another
- **THEN** records are written to the file named by the option

#### Scenario: Environment beats default

- **WHEN** a file configures a log level and `AODEV_LOG_LEVEL` is set without a CLI level
- **THEN** the environment level is used
- **AND** it takes precedence over the code default even when no file configures a level

### Requirement: Configuration loading is traceable without leaking secrets

Startup SHALL issue an INFO record for each read source in the form `read config from <source>` and a separate INFO record for each actual option change identifying the option, old value, new value and overriding source. It SHALL also identify configured backends by id and kind at INFO. Values that are secret or unsafe for INFO SHALL be omitted or redacted. Missing secret variables SHALL be identified by name only.

#### Scenario: Configuration source is logged

- **WHEN** two explicit file sources and the CLI successively change a server setting
- **THEN** the log contains one read record per source applied and a separate record for each value change in order
- **AND** each change record identifies the option, old value, new value and source
- **AND** the log identifies configured backends by id and kind

#### Scenario: Built-in default is logged

- **WHEN** no configuration source overrides the built-in defaults
- **THEN** the log identifies the built-in source and the configured backends

#### Scenario: Credential-bearing options are redacted

- **WHEN** an overridden value contains credentials or a source references a secret environment variable
- **THEN** the log may identify the setting and variable name
- **AND** neither the old nor the new secret value appears
