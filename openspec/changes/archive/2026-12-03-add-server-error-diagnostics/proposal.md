# Proposal

## Why

Server logs can lose the original diagnostic when a backend or another dependency reports a failure that the server handles. One example was a Reflection completion rejected with HTTP 402, where the provider said payment was required and the log omitted that detail.

## What Changes

- Write one single-line `ERROR` record per operational failure in the Python HTTP server, including handled failures during startup, requests, turns, background work and shutdown.
- Apply the same error reporting convention across all backends. Include the failing operation and available safe diagnostic details from the external system on the same line.
- Preserve current chat messages, HTTP responses, streamed events, error classification, retries, recovery and cancellation semantics.

## Capabilities

### New Capabilities

### Modified Capabilities

- `logging` covers server error reporting, safe external diagnostics and deduplication across layers.

## Impact

- Python HTTP server and the core, inference, storage, integrations and tools it calls.
- Existing Loguru configuration and server log destination (`logs/aodev.log` by default).
- Regression coverage across backend adapters, storage and other server failure paths. The HTTP contract and WebUI continue to use the existing error payloads.
