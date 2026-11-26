# Tasks

## 1. Configuration contract

- [x] 1.1 Add the optional nullable integer `memory.digest_budget_bytes` field with minimum zero to the managed patch contract in `api/openapi.yaml`, then refresh generated Python and Web contract types. Verify with `just api-lint` and the existing generated-code checks.
- [x] 1.2 Add HTTP conformance coverage for managed digest-budget writes, validation, and pending values against a regular server that declares configuration writes. Verify the scenarios through HTTP without importing the Python implementation.

## 2. Digest and prompt assembly

- [x] 2.1 Add a bounded digest read over the existing relevant memory list and share the renderer used by the tools. Verify mixed scopes, missing bindings, soft deletion, descending update time, ID ties, hostile delimiters, Unicode, exact fits, and an oversized leading entry in focused core and store tests.
- [x] 2.2 Replace automatic full-text recall in the agent loop with one digest capture per turn and pass it to the shared prompt builder. Verify prompt and history order, an identical digest across model requests despite a memory write, refresh on a later turn, no digest lookup at zero, and normal explicit tool access at zero.
- [x] 2.3 Preserve the memory-message subtype, successful recall event attribution, failure classification, and cancellation behavior. Verify core loop tests, Apple adapter prompt coverage, and event-author conformance. Update default stub-based expectations for an empty digest while retaining coverage for explicit stub search.

## 3. Startup and runtime wiring

- [x] 3.1 Register and validate the budget in the shared startup configuration, including its default, environment override, source reporting, and managed removal. Verify validation, precedence, restart and persistence through server configuration tests and the HTTP conformance cases.
- [x] 3.2 Pass the effective setting to both CLI and HTTP turn creation. Update `docs/aodev.example.toml` and the affected memory guidance in `AGENTS.md`. Verify both runtimes use the same durable entries with a prompt lacking matching words, honor zero, and preserve deterministic ephemeral and conformance behavior.
