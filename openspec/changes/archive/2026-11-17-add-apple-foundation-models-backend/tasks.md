# Tasks

## 1. Contract and SDK feasibility

- [x] 1.1 Verify the supported SDK release, Python signatures, availability reasons, options, transcript encoding and callback thread/loop behavior on supported hardware; record findings and stop for plan revision if history or native execution cannot be represented faithfully.
- [x] 1.2 Amend OpenAPI and schemas with optional backend capabilities and new error kinds, clarify native step accounting, and add implementation-agnostic conformance cases; verify `just api-lint`.
- [x] 1.3 Regenerate server DTOs and web API types using project tooling and verify generation checks and web lint/tests.

## 2. Core protocol and loop

- [x] 2.1 Inventory tool checks and update all backend implementations and test doubles, including conformance, to declare capabilities and accept the revised stream interface; verify shared backend contract tests.
- [x] 2.2 Add conversation affinity and central none-mode rejection without silently dropping configured tools; test none and existing client behavior, including Ollama rejection and llama.cpp settings.
- [x] 2.3 Implement the loop-owned native executor and ordered event/persistence bridge with expected-count handling and cancellation; test ordered text, calls, results, multiple calls, failures and conflicts.
- [x] 2.4 Enforce native budget before each call while retaining client-mode backend-call limits; test boundary values, cancellation during tool calls, and exactly one terminal outcome.
- [x] 2.5 Add generic error kinds and verify propagation in loop and HTTP tests; document capability and error policy in AGENTS.md.

## 3. Apple adapter and configuration

- [x] 3.1 Add the platform-marked optional SDK extra, validated registry settings and lazy injectable SDK boundary; test missing SDK, invalid configuration, check reasons and unchanged other-platform startup.
- [x] 3.2 Implement serialized streaming, snapshot deltas, generation options and metadata; test non-extending snapshots, cancellation, wait logging and lock release.
- [x] 3.3 Implement bounded LRU session reuse, canonical fingerprint, instructions, memory preamble and transcript rebuild; test matches, switches, edits, restarts, tool changes, eviction, failures and cancellation.
- [x] 3.4 Implement supported tool schema conversion and safe callback dispatch to the loop executor; test unsupported schemas, tool error text, ordering, thread handoff and cancellation.
- [x] 3.5 Classify SDK errors and safe diagnostics, including unknown errors and rebuild failures; test each mapping and verify prompt, response and arguments never appear above DEBUG.
- [x] 3.6 Update example TOML, installation and readiness documentation and CLI availability output; verify documented configuration and check behavior with a fake SDK.

## 4. Fixture capture and integration

- [x] 4.1 Add `aodev-devtools apple-fm export-transcript` and test output handling; capture real SDK transcript fixtures on supported hardware without private content.
- [x] 4.2 Add opt-in `integration` and `apple_fm` tests for availability, plain and two-turn reuse, deterministic tool use and real-SDK reconstruction from fixtures; verify skips off supported hardware and run on an available supported Mac.
- [x] 4.3 Run backend protocol tests across stub, fake Ollama, fake llama.cpp and fake Apple SDK, Python lint/tests, API lint and conformance, and web generation/lint/tests; record results and any unavailable hardware-dependent checks.
