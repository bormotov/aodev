# Aodev data directories

Aodev keeps user configuration, persistent databases, logs, and caches in user-owned directories. The default locations do not depend on the directory from which a command is started. The examples below use the application directory name `aodev`.

## Linux and other Unix-like systems

Aodev follows the XDG Base Directory variables. If a variable is unset, the standard fallback is used:

| Content | Default | Override |
| --- | --- | --- |
| Managed configuration (`aodev.toml`) | `~/.config/aodev/` | `XDG_CONFIG_HOME` |
| Session database and persistent data | `~/.local/share/aodev/` | `XDG_DATA_HOME` |
| Logs and state | `~/.local/state/aodev/` | `XDG_STATE_HOME` |
| Aodev cache | `~/.cache/aodev/` | `XDG_CACHE_HOME` |

For example, `XDG_DATA_HOME=/srv/user-data` moves the default session and memory databases to `/srv/user-data/aodev/`. Other unset XDG variables keep their own defaults. Linux and BSD distributions may configure these variables differently; Aodev honors the values present in the process environment.

## macOS

| Content | Default |
| --- | --- |
| Managed configuration (`aodev.toml`) | `~/Library/Application Support/aodev/` |
| Session database and persistent data | `~/Library/Application Support/aodev/` |
| Logs and state | `~/Library/Logs/aodev/` |
| Aodev cache | `~/Library/Caches/aodev/` |

## Windows

The directory resolver maps Aodev configuration to `%APPDATA%\aodev\`, persistent data and logs/state to `%LOCALAPPDATA%\aodev\`, and cache to `%LOCALAPPDATA%\aodev\Cache\`.

**Aodev's Windows runtime is not implemented yet.** The paths above document and test directory resolution only; the CLI and server are not currently supported on Windows.

## Files created on first regular server start

`aodev serve` saves the managed settings to `aodev.toml` in the configuration directory. It creates `aodev.db` and `memory.db` in the persistent data directory. The log sink writes `aodev.log` in the logs/state directory. These are separate locations on Linux and Windows; macOS keeps configuration and databases together under Application Support and logs under Library/Logs.

`aodev run` and `aodev chat` use the same default database locations but do not create or update the managed configuration file. `--config-no-save` also disables managed configuration writes during `serve`.

## Overrides

- `--data-dir PATH` or `AODEV_DATA_DIR` selects a unified directory for managed configuration and the default session and memory databases. If both are supplied, `--data-dir` wins. Relative values are resolved from the command's working directory.
- `--db PATH` or `AODEV_DB` selects the session database only.
- `[memory].path` or `AODEV_MEMORY_PATH` selects the memory database only.
- `--log-file PATH` or `AODEV_LOG_FILE` selects the log file. `[logging].file` can also set it in TOML.
- `--config PATH` adds a TOML configuration layer; it does not move the managed configuration destination. Multiple `--config` files are applied in order.
- `--log-level` and `AODEV_LOG_LEVEL` override the logging level.

## Existing installations

The previous defaults were `./data/aodev.toml`, `./data/aodev.db`, `./data/memory.db`, and `./logs/aodev.log`, relative to the launch directory. Aodev does not move these files automatically. To continue using them, start commands from the same directory and pass both locations, for example:

```sh
aodev serve --data-dir ./data --log-file ./logs/aodev.log
```

For the data directory alone, `AODEV_DATA_DIR=./data` is an environment alternative. The log still needs `--log-file ./logs/aodev.log` or `AODEV_LOG_FILE=./logs/aodev.log`.

### Backend failure history

Session database version 30 records the completion order and visible message anchor of backend
failures. Starting the service against a version 29 database saves a verified
`<session-db>.bak-29` before migrating. To roll back, stop the service and restore that backup
with the version 29 code. The restore discards session writes made after the upgrade. If the
installation upgraded from an earlier version, restore the backup and code for that version.

### Delegated assignments

Session database version 29 stores worker assignments and their pending outcomes with the
session history. Starting the service against a version 28 database saves a verified
`<session-db>.bak-28` before migrating. To roll back, stop the service and restore that
backup with the version 28 code. The restore discards session writes made after the
upgrade. If the installation upgraded from an earlier version, restore the backup and
code for that version.

In the WebUI, open a worker session to see its assignment status and follow the link to
its parent. Stop cancels that assignment even between turns. Descendant assignments
continue and can be stopped from their own sessions. If a deletion is blocked, follow
the links to the active workers, stop the assignments there, and request a new deletion
preview. A worker that finishes after its parent assignment stops still delivers its
result to the parent's transcript.
