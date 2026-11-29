# Design

## Context

`managed_config.py` resolves file layers by backend ID, validates each merge and records provenance. Both startup normalization and `ManagedConfigurationStore.patch` publish through the same revision and backup machinery. File validation currently passes backend entries through the generated PATCH model, whose kind enum and field constraints run before the backend-specific validators. System configuration then enumerates raw leaves for both effective and pending options.

## Goals / Non-Goals

- Share classification across startup, managed writes and HTTP projection so each consumer agrees on which entries are usable.
- Keep the existing HTTP data shapes, managed TOML format, backend selection rules and WebUI controls.

## Decisions

### Preserve the file data and derive the supported configuration

Use the existing option metadata and kind registry to classify each file contribution after resolving its kind, including partial entries that inherit a kind by ID. Validate file shape, identity, duplicates, common fields and recognized values before allowing unsupported data through. For a known kind, retain recognized parameter validation and existing required-setting and credential checks even when an unknown parameter makes the entry inert. Wrong-kind options count as unsupported for that entry even when another kind recognizes the same key.

Keep the original TOML data available to the persistence path. On kind change, clear previous recognized kind-specific settings and provenance, retaining unrecognized leaves under normal precedence. Reclassify under the resolved kind so an explicit kind change or a binary upgrade can recognize preserved data. Use the supported projection before provider initialization or credential resolution. The existing server inventory initialization needs a path that works when the default ID is inert. Agent selection continues to report the existing missing-backend error for that ID, and explicit selection of a supported backend remains available.

Record each unknown kind or option once per source entry and replay diagnostics after the configured logging sinks are installed. An unknown kind yields one diagnostic for the kind. Escape or redact unsafe identifiers and exclude all unsupported option values. Apply kind-aware classification to inventory sanitization and audit paths as well as to System option rows.

### Reuse the managed write path

Validate incoming PATCH data strictly, including null removals and options that are inapplicable to the intended kind. Determine whether a targeted ID is unsupported using the current managed revision and the captured explicit layers. Reject targeted edits atomically. Validate an unrelated candidate using the tolerant file path and publish the full candidate through the existing lock and revision check. This keeps unknown data intact across edits and keeps no-op detection tied to the actual stored values. Exercise a TOML round trip for opaque tables, dates and arrays.

Use supported paths and the resolved kind of each entry to project effective options. Use the stored and startup classifications when projecting pending changes so a valid staged new backend remains visible while opaque data cannot create pending rows. Keep existing masking for recognized secrets and recognized structured options such as Ollama's `options` map.

### Seed inside the writable startup transaction

Compute represented kinds after merging defaults and file layers. Count all entries carrying a recognized kind, including disabled and inert entries. Obtain defaults for each supported kind from the option definitions shared with validation and loading, including Reflection and OpenRouter. Append seeds in stable kind order and prefer the kind string as the ID. If that ID is occupied, including by an inert entry, try `<kind>-2`, `<kind>-3` and so on.

Resolve the inserted options into the same startup snapshot used for validation and backend loading. Attribute generated values to defaults on insertion and to the managed file on subsequent loads. Use the existing normalizer to persist them atomically under the managed lock before serving. Environment and CLI overrides stay outside the saved file. Keep seeding out of PATCH and the shared read-only resolver.

## Risks / Trade-offs

- A known kind with an unknown option becomes unavailable until the file is compatible with the binary. The warning identifies the source and offending option. The existing backend selection path reports unavailable choices.
- Removing the final entry of a seedable kind can regenerate a disabled entry, potentially with the same ID. The removed settings are gone and the seed contains only the kind's defaults. The existing Remove flow stages removal of managed settings.
- Seed creation can expose an implicit dependency on startup contacting a provider or requiring a credential. Test fresh startup with no provider credentials and verify that seeded providers are skipped.

## Migration Plan

Regular writable startup updates an existing managed file through the standard backup path. A downgrade to a binary that rejects a persisted kind or option requires a compatible managed revision or removal of incompatible entries or options from the startup files. Check for edits made after the chosen backup before restoring it.
