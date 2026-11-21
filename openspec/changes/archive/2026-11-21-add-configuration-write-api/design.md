# Design

## Context

`managed_config.py` resolves startup layers, renders TOML, and already holds an interprocess lock across resolution and publication. Its `file_values` includes defaults and explicit files. `system_config.py` projects the effective settings into sanitized API models, and `cli.py` performs server and workspace validation during bootstrap.

## Goals / Non-Goals

**Goals.** Stage validated edits in the managed layer, report the relationship to the running configuration, and reuse startup's storage and validation boundaries.

**Non-goals.** Hot reload, WebUI editing, and backup management are outside this design.

## Decisions

### Contract and profile

Add `patchSystemConfig` at `/v1/system/config` and advertise `system-configuration-write` alongside the read capability for regular server instances with a managed store. A regular `--config-no-save` instance exposes the same metadata and returns `403 config_read_only` on PATCH. The existing conformance profile keeps its read-only routes and omits the write capability. Exercise write conformance against a regular server with disposable managed data.

Return `200` with a `changes` array and the current ETag. Each row uses GET's `key` and optional `backend_id`, with `stored_value`, `effective_value`, optional `overridden_by`, and `restart_required`. Map stale tags to `412 config_conflict` and missing `If-Match` to `428 config_precondition_required`. Require a specific strong ETag previously issued by the service so a wildcard cannot bypass the revision check. Reuse existing validation, authentication, request limits, and problem response conventions. On deployments with CORS enabled, permit `If-Match` and expose `ETag` under the existing origin policy.

### Patch the raw managed layer

Parse the current managed TOML independently of the merged startup result. Apply leaf updates to this document so a deletion stays absent in the staged file and only its next startup resolution can supply fallback values. Ordinary array-valued options replace the array. Merge backend entries by ID, using `id` as the selector and the existing kind-specific merge rules. A table is a container for option updates. A null at a leaf removes its managed setting, including a kind when the resulting entry can resolve one from defaults. A backend entry reduced to its selector can be pruned because it contributes no options.

Share validation of recognized configuration options between startup and PATCH. Preserve unknown keys already accepted from startup files, including in managed files edited through PATCH, and mask their values in public output and logs. Reject unknown keys submitted in PATCH. The current startup checks are spread across configuration resolution, backend builders, and server and workspace settings. Extract reusable validation where needed, checking raw submitted values and the full candidate against startup layering and cross-field rules so current overrides cannot hide an invalid input. Use the startup-captured higher-priority inputs for this check. Keep model initialization, runtime component checks with side effects, listener setup, token generation and logging setup out of the request. Map validation failures to safe option paths and reasons.

### Serialize revision checks with publication

Use the existing managed-file lock for the current-file read, revision check, candidate validation, validation of explicit-path aliases, and publish. Capture a consistent file state from an open descriptor and include a missing-file marker. Use an opaque keyed revision over that state, including the bytes and publication identity, so the tag does not expose an unkeyed fingerprint of a secret. Include process snapshot identity in the validator or scope its signing key to the snapshot. Detect content changes and replacements. Read and compare before parsing for a PATCH so a stale client receives a precondition failure even after an external edit made the file invalid. Use a worker thread for blocking filesystem and lock operations.

Reuse the existing TOML renderer and locked backup and replace primitives. Compare stored option trees before rendering so an empty patch or an equal replacement preserves an existing file byte for byte. Publish and back up using private staging files. Keep the original live file intact on pre-publication failure and clean up artifacts of a failed publication. Report a post-publication rotation error as a cleanup failure in the persistence outcome so clients still receive the committed revision. Use the explicit-path alias checks already performed at startup and cover filesystem aliases that could cause an explicit file to be modified.

### Project pending values from the current managed file

Keep the in-memory startup snapshot for effective values, winner labels and runtime state. Record the actual managed options present immediately after bootstrap, since bootstrap can save defaults and explicit values. Use that baseline to recognize a managed option removed during the run, including an external removal, and compare its lower-priority fallback with the running value. Existing options with equal stored and running values omit `pending_value`. For an option newly staged with no running value, include it in GET using the existing key and backend identity, with `value: null` and `source: default` to represent the absent running option.

Compare values before redacting them so two different secrets that render identically can still yield a pending field. Use the same safe projection for stored, pending, and running response values. Derive `overridden_by` from the running snapshot's winner, including equal-value assignments from higher layers. Keep the startup source list independent of current managed file reads.

## Risks / Trade-offs

- Writers that ignore the managed lock can race a write. Recheck the opened revision immediately before publication to catch detectable external changes. The lock serializes the API and bootstrap, and GET reads a complete managed revision.
- An unreadable or malformed managed file can prevent projection of current pending values. Return a safe problem for a failed current-file read. A malformed file must never be silently replaced by PATCH.
- Error messages and logs can leak secrets through validators or exception formatting. Report allowlisted option identities and safe reasons, sanitize values before producing audit records, and test both valid and invalid secret-bearing inputs.

## Migration Plan

Deploy with the existing managed TOML format and startup precedence. Existing read clients can continue using the original snapshot fields. Continue to use regular startup for activation. Older builds can load a valid managed file written through the API.
