# Tasks

## 1. Shared platform path resolution

- [x] 1.1 Add a shared resolver for config, data, state/log, and cache directories using platform conventions; verify it returns the specified Linux XDG, macOS Library, and Windows known-folder paths with environment overrides covered by focused unit tests.
- [x] 1.2 Add the cross-platform directory helper dependency to the appropriate runtime package and lockfile; verify `uv lock --check` and wheel dependency metadata include it.

## 2. Apply defaults across product entry points

- [x] 2.1 Resolve the managed config, default session database, and default memory database through the shared resolver while preserving `--data-dir` / `AODEV_DATA_DIR` unified-layout behavior; verify focused configuration, session, and memory path tests.
- [x] 2.2 Route default log paths through the state/log directory in every CLI entry point while preserving `--log-file`, config, and environment precedence; verify focused logging and CLI path tests.
- [x] 2.3 Ensure token, session, database, backend commands, `run`, `chat`, `serve`, and Python launchers use identical resolved paths; verify cross-command tests from distinct working directories.
- [x] 2.4 Keep full installed-wheel startup verification on supported Linux and macOS; add a Windows wheel path-only check that imports `aodev_core.paths` and confirms resolved config/data locations without invoking the CLI/server.

## 3. User documentation

- [x] 3.1 Add `docs/data-directories.md` with distinct Linux/Unix-like, macOS, and Windows sections listing config, data, state/log, and cache paths plus environment and CLI overrides; verify every documented default against the resolver tests.
- [x] 3.2 Move wheel installation into the first `Getting Started` section of root `README.md`, provide supported Linux/macOS install/start commands, state Windows runtime support is not implemented, summarize created locations, and link the detailed guide; verify commands and paths agree with the wheel and directory documentation.
- [x] 3.3 Document the breaking default change, absence of automatic migration, and explicit data plus log overrides (`--data-dir ./data --log-file ./logs/aodev.log`); verify the README and detailed guide state the same migration behavior.

## 4. Integration verification

- [x] 4.1 Run the affected Python tests, lint, API-independent package build, and full installed-wheel smoke checks on supported Linux/macOS; verify the Windows path-only check and confirm all supported entry points resolve consistent paths and explicit overrides still win.
