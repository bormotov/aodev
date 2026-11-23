# Tasks

## 1. Store and Turn Resolution

- [x] 1.1 Change the core session/store model so sessions retain an agent reference without a copied `AgentConfig`; update the in-memory store and its tests to resolve current agent and Skill values on each session read.
- [x] 1.2 Add SQLite schema version 8 to remove serialized session configuration while preserving references, legacy filter values, metadata, messages, turns and authors; add migration, verified-backup, rollback/failure and reopen tests, and update the SQLite migration guidance in `AGENTS.md`.
- [x] 1.3 Update SQLite session creation and reads to resolve the referenced current agent and ordered Skill links; add tests proving edits and attachment changes appear in existing sessions while history and authors remain unchanged.
- [x] 1.4 Ensure a turn uses one configuration resolved at start, including on-demand Skill bodies; add tests that an in-flight turn is unaffected by agent or Skill edits and a later turn sees them.

## 2. API Contract and Server

- [x] 2.1 Update OpenAPI, JSON Schemas and examples for live session configuration and the 100-step default, regenerate server DTOs, and verify `just api-lint` and the DTO staleness check pass.
- [x] 2.2 Update session create/read response mapping and HTTP agent defaults to resolve current agent values; add server tests for live reads, active-turn stability, inline compatibility and default steps.
- [x] 2.3 Update HTTP-only conformance checks for agent edits, Skill edits/detachment, existing-session continuation and the 100-step default; verify the conformance suite passes against the Python server.

## 3. CLI and Defaults

- [x] 3.1 Raise default `max_steps` to 100 across core domain objects, composition, CLI, HTTP inputs, persistence fallbacks and examples; add tests for default and explicit values across creation paths.
- [x] 3.2 Update CLI continuation and session inspection behavior to use the referenced agent's current settings, and revise CLI/API configuration guidance in `AGENTS.md` and user docs; verify CLI tests and documented defaults agree.

## 4. WebUI

- [x] 4.1 Update conversation Details to display current resolved agent and Skill values from full session responses, including the refreshed values after agent edits; update UI tests for refreshed sessions and in-flight turns.
- [x] 4.2 Regenerate API client types and verify the WebUI type-generation check and focused UI tests pass.

## 5. Integration

- [x] 5.1 Verify a migrated database retains session history and author identities, and that the same existing session reports the current agent, uses its edited configuration on the next turn, and preserves in-flight turn behavior across the API and CLI.
- [x] 5.2 Run the repository's relevant Python, API conformance and WebUI quality gates and resolve any regressions in the changed paths.
