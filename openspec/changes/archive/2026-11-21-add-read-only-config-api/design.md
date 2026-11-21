# Design

## Context

`managed_config.py` already resolves the layers into values, a per-key source map, successful file reads, and captured file content. The source map uses text labels, some defaults are completed by the server or backend loaders, and early data-directory selection sits outside the normal merge. `aodev serve` already passes a sanitized last-file snapshot to `create_app` for inventory. The Apple backend factory runs the platform and SDK eligibility check during construction and the backend retains its result.

## Goals / Non-Goals

Build one sanitized API snapshot from the same bootstrap that constructs the running server. Keep HTTP serialization local to the server package and leave startup persistence, runtime reload, and client features outside this design.

## Decisions

### Capture source identity at assignment

Record the ordered source entries during resolution and attach the winning layer to each option at the point where bootstrap accepts it. Use a typed layer identity internally so an explicit path that also names the managed file and repeated explicit path arguments still have distinct positions. Path-string matching after resolution would lose those distinctions. Update provenance on equal assignments, and discard stale per-backend provenance when a kind change resets its options.

Represent defaults as used. Represent managed and explicit file layers by successful startup reads. Capture the managed path even when startup found no file. Report the environment and CLI as used when they supply any supported configuration override, including early data-directory selection when applicable. Capture the actual argument source where Typer also accepts an environment value, so an environment fallback retains the `env` label.

### Project effective options using configuration-file keys

Use a typed response with `managed_path`, `options`, and optional component runtime metadata. Each option record carries its key path as an array of config-key segments, a JSON-compatible `value`, and the public `source` label. A backend option uses its TOML key path and a separate `backend_id` indexed from the entry's `id`. This preserves literal keys and opaque IDs when a segment contains punctuation. The sources response carries an ordered `sources` array whose entries have `kind`, nullable `location`, and a `used` boolean. File locations are the absolute paths used at resolution. Defaults, env, and CLI have null locations.

Derive the projection from accepted settings and the same default definitions used by bootstrap. Include loader-supplied defaults such as the database path, and use null for supported optional settings with no effective value. Use effective public settings at the configuration boundary and preserve configured values for runtime-disabled components. Scope the per-option list to server startup settings with config-file keys. Report the bootstrap data-directory choice through the managed path and the layer-use flags. Launcher controls such as `--open` and `--config-no-save` have no config-file option record. The existing inventory remains a file-content summary for its current clients.

### Sanitize during capture

Use the inventory sanitizer's conservative disclosure policy for the structured projection, with shared masking logic where behavior permits. Mark known public settings explicitly. Mask secret fields, omit sensitive content from diagnostic reasons, and mask opaque provider structures whose nested values cannot be classified. For URL-valued options, strip credential-bearing userinfo and withhold unclassified query or fragment contents. Keep environment reference names without looking up or copying their resolved contents. Only pass the sanitized snapshot into the HTTP handlers. Reusing the inventory TOML text as the API payload would omit defaults and overrides and require clients to parse a display format.

### Capture runtime state from bootstrap

Read the recorded Apple backend eligibility outcome from the existing startup check, keyed by backend ID, and turn it into a safe reason such as the macOS and Apple Silicon prerequisite. Runtime metadata describes the affected component separately from its configured options. Use a public reason derived from the failure category when a provider exception contains arbitrary text. A live health check could trigger backend work and report a different state from startup.

### Register protected routes when a snapshot is supplied

Pass the sanitized snapshot from `aodev serve` into `create_app` and use the existing protected route, request-ID and problem-response paths. Advertise the capability when both operations are available, including the conformance serve profile with its captured configuration and existing authentication policy. The conformance profile's execution backend is a runtime fixture and has no config-file option record. App factories without a startup snapshot omit the capability and its routes. This also allows other implementations to adopt the endpoints independently.

## Risks / Trade-offs

- Effective values drift from actual startup behavior → exercise both the projection and the real serve bootstrap, especially default paths, loader defaults, CLI argument sources, and unset fields.
- A backend changes kind and inherits an earlier kind's source → reset the affected provenance at merge time and test the newly applied defaults.
- Credentials enter an allowlisted option through a URL or provider data → redact during capture and test the serialized payloads for secret literals.
- A managed file first appears after resolution → use captured read status even when startup persistence succeeds.

## Migration Plan

Release the contract and Python support together. Consumers use capability discovery. Rollback restores the previous server version and removes the advertised capability. This change requires no data migration.
