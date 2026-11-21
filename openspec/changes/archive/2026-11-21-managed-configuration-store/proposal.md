# Proposal

## Why

Today, the Python application selects a single TOML file or falls back to a stub-only configuration. The application needs a durable configuration it can create on first startup and reuse on later runs, with a foundation for future API and WebUI editing.

## What Changes

- Resolve the data directory first and load code defaults, managed TOML, repeatable `--config` files in argument order, environment overrides, and CLI overrides. Resolve each option independently and retain its final source.
- Enable built-in components by default. Leave model names and other external inputs unset, and evaluate platform readiness for the current run. Workspace permissions continue to require explicit configuration.
- On regular server startup, persist the combined defaults and file layers as managed TOML unless `--config-no-save` is set. Write changed content atomically, retain ten prior versions, and leave explicitly supplied source files untouched.
- At INFO, record each source read and each changed option with its previous value, new value, and source. Omit secret values.
- **BREAKING** Stop auto-discovering `./aodev.toml` and selecting a config file through `AODEV_CONFIG`. Supply a TOML file explicitly with `--config`.

## Capabilities

### New Capabilities

- `managed-configuration` — bootstrap, layered resolution, per-option provenance, and managed TOML persistence.

### Modified Capabilities

- `backend-config` — layered TOML backend entries and valid defaults with unset model inputs.
- `apple-foundation-models` — startup platform eligibility and runtime-only disablement.
- `cli` — shared configuration resolution, bootstrap flags, and default startup behavior.
- `dev-launcher` — ordered forwarding of repeatable config inputs.
- `http-api-server` — layered server settings during bootstrap.
- `logging` — resolved logging settings and sanitized per-source and per-option startup diagnostics.
- `system-inventory` — map layered startup file inputs onto the existing single-file configuration snapshot.
- `workspace-tools` — validate the workspace root from effective configuration.

## Impact

The Python server composition root, CLI, backend registry and adapters, and development launchers consume the shared resolver. Existing inventory clients keep the current HTTP response shape. Configuration endpoints, WebUI changes, migration, hot reload, encryption, and system-wide or per-user config discovery are out of scope.
