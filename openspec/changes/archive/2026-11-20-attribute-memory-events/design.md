# Design

## Context

The loop awaits `Memory.recall` and emits `MemoryRecalled` with the returned records. The HTTP mapper emits only the event type and turn id. Exceptions from recall reach the runner's existing exception handlers. The runner already persists a loop failure's `source` and reuses it in the terminal event and turn response.

## Goals / Non-Goals

Use one producer identity at the recall boundary and carry it through the existing event and failure paths. The recall data continues to live in the prompt path described in the [proposal](proposal.md).

## Decisions

- Add a read-only `author` to the internal `Memory` protocol, constructed through the core author helpers. Give `StubMemory` the implementation id `stub-memory`. Let the adapter declare the id so it survives process restarts, changes to record content, and class renames.
- Capture the configured author before recall and attach it to `MemoryRecalled` on success. The HTTP mapper serializes the author using the shared DTO. The JSON Schema and OpenAPI require the author for this event and constrain its kind to `memory` in the event-specific condition, leaving the shared author kind open.
- Classify a recall exception at the narrow recall boundary, where the producer is known. Preserve the runner's current classification and detail rules for recall exceptions. A typed `BackendError` maps to `backend_error` with its existing error kind and detail fallback. `StorageError` and other ordinary exceptions map to `storage_error` with their existing detail. Let task cancellation propagate. Emit the existing `TurnFailed` with the memory author as its source so the runner follows its normal finalization path.
- Extend the existing authors conformance test. For failure coverage, inject a failing memory in Python tests and check the terminal event and fetched turn. This keeps the conformance profile's existing commands and capabilities.

## Risks / Trade-offs

- An overly broad catch could attribute unrelated errors to memory. Bound it to invoking recall and materializing its result.
- Strict validators against the old event schema reject the added field. Publish the updated schema with the server change. V1 clients follow the contract's existing rule for new response fields.
- The turn schema's descriptive mapping duplicates OpenAPI's. Update both so readers get the same failure-source rules.

## Migration Plan

Regenerate tracked contract bindings as needed from their source schemas and release the contract and producer together. The existing source columns hold the memory identity. Rollback uses the prior server and contract, and previously recorded sources remain readable through the open author shape.
