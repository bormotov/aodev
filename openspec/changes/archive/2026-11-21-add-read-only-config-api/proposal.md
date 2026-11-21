# Proposal

## Why

The server resolves configuration from several layers and can persist the file-layer result to a managed file. API clients need to inspect the values in effect for the running process, identify which startup input supplied each value, and explain why a configured component is disabled.

## What Changes

- Add protected `GET /v1/system/config` to return effective startup values under their configuration-file keys, per-option provenance, the managed file path, and separate state and reasons for options or components disabled by a startup platform check.
- Add protected `GET /v1/system/config/sources` to report the startup layers from lowest to highest priority, including their locations where applicable and whether the server read or used them.
- Mask sensitive values before serving the captured startup view. Advertise both operations through the optional `system-configuration` capability in `GET /v1/info`.
- Out of scope are configuration writes, runtime reload, WebUI or CLI features, and changes to authentication.

## Capabilities

### New Capabilities

- `system-configuration` provides read-only access to effective startup configuration, provenance, and runtime disablement.

### Modified Capabilities

## Impact

Adds two operations and response schemas to the v1 HTTP contract, capability-gated HTTP conformance coverage, and a sanitized projection of the Python server's startup state. The existing inventory endpoint continues to serve its captured file summary.
