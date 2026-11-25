# Proposal

## Why

Memory already has durable storage and scoped recall, but HTTP clients cannot manage entries or inspect the store. A shared HTTP contract lets clients use memory consistently with the Python single-host service and a future Rust cluster implementation.

## What Changes

- Add authenticated operations to create, read, update, and soft-delete memory entries, including their scope and provenance.
- Expose contextual search and cursor-based listing. Relevant memory is the default, with explicit options to search or list all memory and include deleted entries.
- Expose live entry counts, storage location and size where applicable, and the last write time. Keep using system inventory for the memory implementation type.
- Advertise the optional Memory API in service discovery and define its schemas, examples, and problem responses in the shared HTTP contract.
- Out of scope are UI changes, export and import, vectors and embeddings, consolidation, compression, and physical deletion.

## Capabilities

### New Capabilities

### Modified Capabilities

- `memory` gains a public entry lifecycle, contextual queries, and live store statistics.

## Impact

The change adds to the v1 API, shared schemas, generated types, and black-box conformance suite. The Python server will expose the memory store it already uses for recall. The shared contract uses opaque identifiers, and storage diagnostics can be unavailable on deployments where they are inapplicable.
