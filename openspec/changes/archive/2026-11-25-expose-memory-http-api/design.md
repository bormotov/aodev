# Design

## Context

The core memory interface already implements scoped add, get, update, delete, list, and search. Regular Python runtimes share the SQLite memory store in the resolved data directory. System inventory exposes the implementation type, and system configuration exposes startup settings. Neither exposes the live memory file and entry statistics. The conformance profile uses a deterministic recall stub that discards writes.

## Goals / Non-Goals

Use the existing memory store for both the HTTP API and regular agent recall. Keep the shared contract independent of storage technology and deployment topology. The proposal defines the product scope. The design also leaves the turn loop, session write defaults, and SQLite schema unchanged.

## Decisions

### Expose an optional top-level v1 resource

| Method and path | Operation ID | Success |
| --- | --- | --- |
| `POST /v1/memory/entries` | `createMemoryEntry` | `201` with the created entry |
| `GET /v1/memory/entries` | `listMemoryEntries` | `200` with `items` and an optional continuation `cursor` |
| `GET /v1/memory/entries/{entry_id}` | `getMemoryEntry` | `200` with the entry |
| `PATCH /v1/memory/entries/{entry_id}` | `updateMemoryEntry` | `200` with the updated entry |
| `DELETE /v1/memory/entries/{entry_id}` | `deleteMemoryEntry` | `204` |
| `GET /v1/memory/search` | `searchMemoryEntries` | `200` with `items` |
| `GET /v1/memory/stats` | `getMemoryStats` | `200` with live store statistics |

Top-level resource paths work for both system entries and scope-bound entries. The Python server registers the routes and advertises `memory` only when the composed store supports the complete capability. The existing authentication middleware protects all seven operations. In the current single-owner deployment, an authorized caller can manage the whole store. Any future access restrictions must be enforced independently of user-supplied context selectors.

### Map HTTP input to the existing memory operations

- Represent scope as `{kind, binding_id}`. Omitted or null `binding_id` is valid for system scope, and a nonempty opaque ID is required otherwise. Scope and context IDs are match keys, so HTTP does not require corresponding records in the session database. This allows queries against historical bindings and across deployment shapes.
- Map create to `MemoryInput`, with required string `text`, optional scope defaulting to system, optional metadata defaulting to an empty JSON object, and empty source provenance. Return `source` with nullable `agent_id` and `session_id` so an internally created entry retains its provenance on reads.
- Map PATCH to `MemoryPatch` and use a strict JSON object with one or more of `text`, `scope`, and `metadata`. Omission preserves a field, and explicit null is invalid for those fields. Scope and metadata are replaced as whole values, so use `application/json` and document replacement semantics explicitly. A merge patch would have different semantics for metadata members and nulls.
- Pass the same query shape to get, list, and search. Defaults are relevant mode, no context selectors, and `include_deleted=false`. Mutations address the opaque entry ID directly after authentication.
- List and search default to `limit=50` and accept 1 through 200. List passes the opaque cursor to the store and clients reuse the query that produced it. Search takes required `q` and returns a bounded ranked result without a continuation because core search exposes a limit. Keeping separate operations lets a blank search return zero matches while listing still enumerates eligible entries.
- Use generated DTOs and existing problem helpers. Map bad inputs, including malformed cursors, to `400 validation_error`, missing entries to `404 memory_not_found`, and storage failures to a generic server problem. Keep entry text, metadata, and search queries out of INFO logs, including request logging.

### Calculate statistics through the memory store

Add a small asynchronous statistics interface for the manageable store, leaving the recall protocol and stub independent. Use a single SQLite read snapshot to compute counts and the maximum entry change timestamp. The response contains `total_entries`, `deleted_entries`, `by_scope` (all five scope keys), `by_project` (project ID to count), and `last_write_at`. Include deleted rows in both breakdowns. Compute the last write from the latest recorded update or first deletion, since created rows start with the same creation and update timestamp. Update and delete already persist the required timestamps, so statistics need no additional schema or write ledger.

Include nullable `storage_location` and `storage_size_bytes` in the stats response. For SQLite, report the resolved memory database location and byte length of the main database file, sampled independently of the entry snapshot. A storage diagnostic can be null when unavailable, including on distributed deployments. The inventory endpoint continues to identify the implementation. Adding live memory counts to inventory would make every inventory request aggregate the store.

## Risks / Trade-offs

- Store-wide statistics can get more expensive as memory grows. Aggregate in SQLite and return only counts, with one project bucket per stored project binding.
- Cursor traversal reflects concurrent writes. Navigation guarantees apply to an unchanged store and a consistent query.
- Capability gating can hide an unexercised test suite. Run the Memory HTTP conformance tests explicitly against a regular server with an isolated data directory, and retain the existing stub-backed profile for deterministic turn tests.

## Migration Plan

Publish the additive contract and regenerate types, then deploy the routes against the existing memory database. Existing rows become visible through the API under their stored scopes. Rolling back the server removes the capability from discovery and leaves persisted memory usable by the previous server.
