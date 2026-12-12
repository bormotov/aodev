# Spec Delta

## MODIFIED Requirements

### Requirement: Defaults, environment and options have a fixed precedence

The log file SHALL default to `aodev.log` in the platform's user state/log directory and the level to `INFO`. Logging settings SHALL use the managed configuration source order, including the persisted `[logging]` settings and the existing `AODEV_LOG_FILE` and `AODEV_LOG_LEVEL` environment overrides.

#### Scenario: Option beats environment

- **WHEN** `AODEV_LOG_FILE` names one file and `--log-file` names another
- **THEN** records are written to the file named by the option

#### Scenario: Environment beats default

- **WHEN** a file configures a log level and `AODEV_LOG_LEVEL` is set without a CLI level
- **THEN** the environment level is used
- **AND** it takes precedence over the code default even when no file configures a level

