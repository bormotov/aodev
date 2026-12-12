# Proposal

## Why

Installed Aodev currently places its managed configuration and databases under `./data` and its log under `./logs`, so the location changes with the process working directory and may be unwritable or surprising outside a checkout. Adopt familiar per-user locations on Linux/Unix, macOS, and Windows so every Aodev entry point finds the same user configuration and persistent state regardless of where it is launched.

## What Changes

- Resolve default configuration, persistent data, state/log, and cache directories according to the host platform and applicable XDG environment variables. Windows path resolution is included, while Windows runtime support remains unimplemented.
- Use these defaults consistently in all currently supported Python CLI commands, `serve`, and development launchers; keep explicit `--data-dir`, `--db`, `--config`, `--log-file`, and environment overrides available.
- Keep configuration, databases, logs/state, and recreatable cache in their appropriate platform locations, with a single documented per-user application root where the platform convention groups them.
- Add a standalone documentation page with a short section for Linux/Unix, macOS, and Windows, including concrete default paths and override options.
- Move the wheel installation instructions to the first `Getting Started` section in the root README. Show installation from a release wheel on supported systems, how to start Aodev, the default location where files are created, and a link to the detailed platform-path guide. State that Windows runtime support is not implemented yet.
- **BREAKING**: Installed commands without explicit paths stop using working-directory-relative `./data` and `./logs` defaults. Existing files are not silently moved; document how to retain them with `--data-dir ./data` plus `--log-file ./logs/aodev.log`.

## Capabilities

### New Capabilities

- `platform-directories`: Resolve and expose platform-appropriate per-user directories for Aodev configuration, persistent data, state/logs, and cache consistently across entry points.

### Modified Capabilities

- `cli`: All runnable CLI commands use the same platform-aware defaults and honor explicit path overrides.
- `managed-configuration`: The managed configuration file is located under the platform's user configuration directory by default, while preserving configuration precedence and explicit data-directory selection.
- `logging`: The default log destination follows the platform's user state/log convention instead of the current working directory.
- `memory`: The default memory database follows the platform's persistent user-data directory and remains separate from the session database.

## Impact

Affected code includes shared Python path resolution, CLI and server startup, logging setup, SQLite session and memory path defaults, launchers and tests. The change adds or adopts a cross-platform directory helper dependency. Documentation changes include a new platform-path guide and a first-section wheel Getting Started flow in `README.md`. No HTTP API change is expected. Windows directory mapping is implemented and tested independently; the Windows CLI/server runtime and wheel startup are explicitly out of scope. Existing explicit configuration layers and path flags remain supported; automatic migration of existing relative-path data is out of scope.
