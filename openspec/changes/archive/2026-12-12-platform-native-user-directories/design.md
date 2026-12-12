# Design

## Context

See proposal.md - Why. Today the managed configuration resolver derives `./data` from the process working directory; session and memory databases inherit that data directory, while logging defaults to `./logs/aodev.log`. The existing `--data-dir` and `AODEV_DATA_DIR` bootstrap overrides intentionally select a unified directory before ordinary config layers are read.

## Goals / Non-Goals

**Goals:**

- Centralize platform path selection so all currently supported entry points agree on locations; validate Windows path mapping without claiming Windows runtime support.
- Separate platform-default configuration, user data, state/logs, and cache locations while preserving the unified-directory semantics of explicit data-directory overrides.
- Explain defaults and migration choices for wheel users on all three platforms.

**Non-Goals:**

- Automatically move, copy, or delete existing working-directory-relative files.
- Change per-option configuration precedence, database formats, API resources, or package/resource lookup inside the wheel.
- Add platform-specific service installers or OS service managers.

## Decisions

### Use one shared platform directory resolver

Use a cross-platform directory helper (`platformdirs` or an equivalent dependency) behind a small Aodev resolver. The resolver returns configuration, data, state/log, and cache paths; callers should not independently assemble home-directory paths. XDG variables and platform conventions are handled centrally, including macOS Library locations and Windows known folders. This is preferable to hand-rolled `HOME`, `%APPDATA%`, and `XDG_*` parsing, which would duplicate fallbacks and Windows Known Folder behavior.

The resolver belongs at a layer importable by both configuration/bootstrap code and the logging entry point. Keep it free of filesystem writes; the existing consumers create directories only when they create a config, database, or log. Retain the existing invariant that bootstrap paths are resolved before normal configuration layers.

### Keep the override contract and precedence

When neither `--data-dir` nor `AODEV_DATA_DIR` is supplied, configuration defaults to the platform config directory and session/memory databases default to the platform data directory. `--data-dir` continues to beat `AODEV_DATA_DIR`; either explicitly selects the legacy unified layout where the managed config and default database are children of that directory. `--config`, `--db`, `memory.path`, and `--log-file` override only their respective resources, subject to existing layer precedence. Existing `--config-no-save`, conformance, and read-only command behavior remains unchanged.

This keeps scripts and deployments that already pin `--data-dir` stable, while unconfigured users get platform defaults. Do not infer or read current-directory `aodev.toml`, and do not introduce `AODEV_CONFIG`.

### Apply one resolver to every entry point

The currently supported product CLI, `serve`, token/session/database/backend commands, and Python launchers must share the resolved paths. In-process defaults must not retain constants such as `logs/aodev.log` that bypass bootstrap resolution. Exercise the resolver from the built wheel on Windows without invoking the server or other commands. For the current Rust skeleton, record the same contract for any future runnable command rather than adding a second path policy before that implementation exists.

Packaged models, built-in Skills, documentation, and WebUI assets remain read-only package resources and are not relocated into user data directories. Model-provider caches owned by third-party libraries are outside this change unless Aodev explicitly configures them.

### Document concrete locations and legacy recovery

Add `docs/data-directories.md` with one section each for Linux/Unix-like systems, macOS, and Windows. List the exact configuration, data, state/log, and cache paths and their controlling environment variables. State clearly that Aodev CLI/server runtime support on Windows is not implemented yet; Windows path resolution can be checked independently. Include the legacy layout (`./data` and `./logs`) and show how `--data-dir ./data --log-file ./logs/aodev.log` retains it. Put a compact wheel-based Getting Started section first in the root README, use supported-system commands, and link to the detailed guide.

## Risks / Trade-offs

- [Risk] Existing users may start against a new empty database after the default changes → Do not silently migrate; document `--data-dir ./data` and `AODEV_DATA_DIR=./data` recovery, and call out the breaking default in release notes.
- [Risk] Users may interpret Windows path documentation as a claim that the complete application runs there → State that runtime support is not implemented and run only a path-resolver check on Windows.
- [Risk] A path helper may return different directories than users expect under XDG overrides, redirected Windows profiles, or a macOS sandbox → Test each platform's returned paths and document the exact helper semantics; keep explicit path overrides available.
- [Risk] Logging is configured before some command-specific settings → Resolve the log default through the same shared path resolver at each entry point, then allow config, environment, and CLI sources to retain their existing precedence.

## Migration Plan

1. Add the shared resolver and use it to derive defaults for managed config, session DB, memory DB, log file, and cache.
2. Preserve all explicit overrides and the existing unified `--data-dir` behavior.
3. Update focused tests and wheel verification for Linux, macOS, and Windows path resolution.
4. Add the platform directory guide and put the wheel Getting Started flow first in README.
5. On rollback, restore the prior release. Since no files are moved, data written under the new defaults remains in place; users can point the old release to it with explicit paths if needed.
