# Tasks

## 1. Prerequisites

- [x] 1.1 Reconcile `add-first-webui-slice` with the chosen order, complete it against the current string contract and sync its `webui` spec; verify the UI and its tests pass before this retrofit.
- [x] 1.2 Confirm the no-external-client premise for the explicitly requested v1 break; if false, stop for a compatibility decision and record the outcome before editing the contract. The request states that no clients outside this repository use v1; implementation proceeds on that basis.

## 2. Contract and conformance

- [x] 2.1 Update OpenAPI, schemas and examples for role unions, extensible typed parts, generation metadata and text-only turn input; preserve timestamps and verify `just api-lint` plus example and unknown-part validation.
- [x] 2.2 Define reasoning event payloads and `/think` conformance profile; extend black-box tests for typed messages, metadata, reasoning and invalid inputs while preserving existing cases, and verify tests against contract fixtures.

## 3. Domain, persistence and loop

- [x] 3.1 Implement immutable role-specific messages, validated typed parts, opaque unknown-part round-trip and text accessor; run domain tests for valid and invalid combinations.
- [x] 3.2 Implement SQLite migration and WAL-consistent verified backup, atomic rebuild and concurrent-open protection; test previous-version databases, the user-approved conversion of invalid legacy roles/fields, backup failure, restore, migration rollback, identifiers and timestamps.
- [x] 3.3 Update in-memory and SQLite stores and shared contract tests for parts, metadata and unknown fields; verify close/reopen and round-trip tests pass.
- [x] 3.4 Extend chunks, completion aggregation and loop for ordered reasoning, per-call metadata, backend overrides and prompt stripping; run core tests including cancellation, tools and reasoning exclusion.
- [x] 3.5 Implement `/think` in stub and conformance backends; verify reasoning precedes reply and existing triggers remain intact.

## 4. Inference adapters

- [x] 4.1 Verify official Ollama documentation for thinking request and response fields, implement `think`, reasoning mapping and reported model identity; run mocked adapter and prompt isolation tests and document configuration.
- [x] 4.2 Update llama.cpp text-only prompt mapping and model filename metadata without parsing inline tags; run mapping and backend tests.

## 5. Server and CLI

- [x] 5.1 Regenerate server DTOs, update request validation, domain mappers and event payloads; test role unions, invalid input, reasoning streaming and metadata against the revised contract.
- [x] 5.2 Update CLI turn inputs, `sessions show --reasoning` and `--full`, and JSON/Markdown exports; test default hiding, explicit display, metadata and unknown-part exports and document options.

## 6. WebUI retrofit

- [x] 6.1 Regenerate web API types and update transcript and reducer for typed parts, reasoning and generation captions; run unit/component tests for unknown parts, multi-step streaming and safe rendering.
- [x] 6.2 Extend contract-derived fixtures and Playwright coverage with `/think`; verify reasoning is collapsed and metadata appears against the real conformance server.

## 7. Integration

- [x] 7.1 Update `AGENTS.md` and relevant documentation for message invariants, reasoning privacy, migration backup and the one-time compatibility transition; verify documented commands and rollback instructions.
- [x] 7.2 Run Python lint and tests, API lint and live conformance, web generation check, lint, unit/component tests, build and end-to-end tests; verify all contract-visible scenarios and report existing failures separately.
