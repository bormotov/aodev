# platform-directories Specification

## Purpose

Resolve Aodev's per-user configuration, persistent data, state/log, and cache locations according to platform conventions. Supported runtime entry points share these defaults independently of their current working directory; Windows path mapping is defined while Windows runtime support remains unimplemented.

## Requirements

### Requirement: Default directories follow host platform conventions

Aodev SHALL place user configuration, persistent data, state/log files, and recreatable cache in per-user directories appropriate to the host platform. Linux and Unix-like systems SHALL honor the XDG Base Directory variables and their specified defaults. macOS SHALL use the user's Library directories. Windows SHALL use the user's known application data folders.

#### Scenario: Linux uses XDG defaults
- **WHEN** Aodev runs on Linux with no XDG directory variables set
- **THEN** configuration is stored under `~/.config/aodev`
- **AND** persistent data is stored under `~/.local/share/aodev`
- **AND** state and logs are stored under `~/.local/state/aodev`
- **AND** cache is stored under `~/.cache/aodev`

#### Scenario: Linux honors XDG overrides
- **WHEN** one or more valid absolute `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, or `XDG_CACHE_HOME` values are set
- **THEN** the corresponding Aodev directory is resolved under that base directory
- **AND** unset variables use their XDG-defined defaults

#### Scenario: macOS uses Library directories
- **WHEN** Aodev runs on macOS without explicit path overrides
- **THEN** configuration and persistent data use `~/Library/Application Support/aodev`
- **AND** state and logs use `~/Library/Logs/aodev`
- **AND** cache uses `~/Library/Caches/aodev`

#### Scenario: Windows path resolution uses known user folders
- **WHEN** the directory resolver runs on Windows without explicit path overrides
- **THEN** configuration uses the user's roaming application data folder under `aodev`
- **AND** persistent data, state, logs, and cache use the user's local application data folder under `aodev`

### Requirement: Default paths are independent of the working directory

When no path override is supplied, every runnable Aodev entry point SHALL resolve the same per-user paths for that user and host, regardless of its current working directory.

#### Scenario: Start from different directories
- **WHEN** the same user invokes a regular CLI command and `aodev serve` from different working directories without path overrides
- **THEN** both resolve the same managed configuration and persistent data locations
- **AND** neither creates default configuration, database, log, or cache files in the working directory

### Requirement: Explicit path overrides retain precedence

Explicit CLI paths and documented environment overrides SHALL take precedence over platform defaults. Existing explicit `--data-dir`, `--config`, `--db`, and `--log-file` options SHALL continue to select their documented locations.

#### Scenario: Explicit data directory is selected
- **WHEN** `--data-dir` and `AODEV_DATA_DIR` identify different locations
- **THEN** `--data-dir` selects the managed configuration and default persistent data location

#### Scenario: Environment data directory is selected
- **WHEN** `AODEV_DATA_DIR` is set and `--data-dir` is absent
- **THEN** the selected data directory supplies the managed configuration and default persistent data location

#### Scenario: Individual paths override platform defaults
- **WHEN** an explicit config file, session database path, or log file path is supplied
- **THEN** that resource uses its explicit path while unspecified resources retain platform defaults

### Requirement: Aodev documentation explains platform locations

The user documentation SHALL provide separate concise sections for Linux/Unix-like systems, macOS, and Windows, identify the default configuration, persistent data, state/log, and cache directories, and explain supported path overrides. The Windows section SHALL state that Aodev runtime support on Windows is not implemented yet and that the listed Windows paths describe directory resolution only.

#### Scenario: User looks up a platform path
- **WHEN** a user follows the root README's data-location link
- **THEN** the linked document identifies the relevant platform's default locations and override options
- **AND** the Windows section identifies the current runtime support limitation

