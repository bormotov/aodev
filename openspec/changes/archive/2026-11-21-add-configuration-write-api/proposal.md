# Proposal

## Why

Clients can inspect the effective startup configuration and its sources. A managed configuration write API will let clients stage edits for the next restart and report which settings are overridden, paving the way for future WebUI editing.

## What Changes

- Add authenticated `PATCH /v1/system/config` with a partial configuration document. Values set managed options and `null` removes an option from the managed layer.
- Return a managed revision ETag on configuration reads and require `If-Match` for writes. Reject stale revisions and invalid patches before publishing changes.
- Reuse atomic managed-file publication and ten-version backup rotation. Skip persistence for no-op patches and report a read-only error when startup used `--config-no-save`.
- Report each changed option's stored and running values, any higher-priority source, and the restart requirement. Extend GET with pending values while retaining the running snapshot.
- Apply the existing secret masking policy to config values in responses and write diagnostics. Log each changed option and the persistence outcome.

## Capabilities

### New Capabilities

### Modified Capabilities

- `system-configuration` gains conditional managed writes, revision and pending state, and safe write reporting.
- `logging` permits sanitized option values in configuration change records and defines the persistence outcome record.

## Impact

- OpenAPI, JSON Schemas, generated API models and client types, and HTTP conformance tests.
- Python server startup, configuration validation and persistence, configuration routes, and their tests.
- WebUI behavior, hot reload, backup listing and restoration, per-option UI metadata, and authentication changes are outside this change.
