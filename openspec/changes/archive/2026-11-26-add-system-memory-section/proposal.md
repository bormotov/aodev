# Proposal

## Why

The System page identifies the memory implementation, but users have no place to inspect the persistent store or its entries. A Memory tab brings storage settings, store statistics, and basic entry management into the same System view as the other components.

## What Changes

- Add a Memory tab with an editable database location, the size of the running database, and the existing configuration source, pending change, and restart indicators.
- Show total and deleted entries, counts by scope and project, and the time of the last write.
- Browse entries across the permitted store with pagination, exact filters by workspace, project, agent, or user binding, full-text search, and an Include deleted switch. Open an entry to see its full text, metadata, scope, provenance, and timestamps.
- Allow users to mark a live entry as deleted while retaining its record.
- Keep manual creation, content editing, restoration, bulk operations, import and export, and vector search out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `memory` gains configurable SQLite storage and optional exact scope filtering for HTTP list and search.
- `system-configuration` exposes and stages the memory database location through the existing managed settings flow.
- `cli` uses the same configured memory database as the regular server.
- `webui` gains the Memory settings, statistics, and entry viewer in System.

## Impact

The change extends the v1 OpenAPI contract and configuration patch schema additively. It affects Python startup configuration, SQLite memory queries, HTTP conformance coverage, and the System WebUI. The current data-directory location remains the default.
