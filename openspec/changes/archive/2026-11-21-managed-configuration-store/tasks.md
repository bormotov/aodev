# Tasks

## 1. Resolve configuration and track sources

- [x] 1.1 Introduce shared code defaults and a single resolver in the Python server package. Test data-directory precedence, default database location, ordered partial TOML inputs, environment and CLI conversion, explicit false and empty values, per-option provenance, and source-aware errors for invalid files.
- [x] 1.2 Implement merge and validation for backend entries keyed by id. Test omitted backend tables, partial updates, independent ids, kind changes, duplicate ids within a source, invalid values, and secret-reference validation.
- [x] 1.3 Resolve logging settings through the same inputs and replay sanitized source and override records through the shared Loguru setup. Test order, threshold, equal assignments, credential redaction, and unchanged stdout behavior.

## 2. Save and recover managed configuration

- [x] 2.1 Render the validated file-layer values as deterministic TOML with the managed header. Test round-tripping supported values, optional unset values, external inputs, and secret references. Verify runtime overrides, resolved credentials, and runtime readiness are absent.
- [x] 2.2 Publish changed managed files atomically with a per-store lock, prior-version backups, and ten-version retention. Test first save, repeat no-op, no-save, explicit file alias handling, concurrent starts, and backup or publication failure. Verify source files remain untouched and previous live bytes survive failed saves.

## 3. Compose configured backends

- [x] 3.1 Provide defaults for every built-in backend and keep the stub selected by default. Test listing without contacting providers and readiness or generation failure for unset Ollama and llama.cpp model inputs.
- [x] 3.2 Run the Apple Foundation Models platform and SDK eligibility checks during startup. Test eligible and ineligible runs with injected platform and SDK outcomes and verify the configured value survives a save and restart.

## 4. Wire product and developer commands

- [x] 4.1 Route regular serve, run, chat, token, backend commands, and config-consuming session and database commands through the resolver. Test repeated flags, shared DB and token selection, workspace permission gates, argument-free startup, normal save, no-save, and conformance isolation.
- [x] 4.2 Reuse the captured startup file for the existing inventory snapshot and sanitization. Test layered file selection, a first launch with no file input, and a file changed after startup. Verify the existing inventory contract through its conformance tests.
- [x] 4.3 Forward repeatable config flags in both launcher entry points. Test argument order and server argument passthrough.
- [x] 4.4 Update AGENTS.md, the example TOML, and startup documentation for source order, path selection, retired implicit file inputs, and backups. Verify the example loads with `--config` and demonstrate a one-off run with `--config-no-save`.

## 5. Verify integrated startup

- [x] 5.1 Start in an isolated working directory with no arguments, restart after layering explicit files and a temporary port override, and verify the managed settings, backup behavior, and stub availability. Run Python lint and tests, API lint, and HTTP conformance against the conformance profile.
