# Tasks

## 1. Contract and black-box tests

- [x] 1.1 Add the shared author and participant shapes, required response fields, and protected `getMe` operation to OpenAPI and the corresponding JSON Schemas and examples. Cover event-embedded messages through the message schema. Document open participant kinds, opaque identities, and server ownership of author assignment in `api/CONVENTIONS.md`. Regenerate Python DTOs with `uv run --package aodev-devtools aodev-devtools api gen-models` and verify with `just api-lint`.
- [x] 1.2 Add HTTP-only conformance coverage for `getMe`, author rejection in requests, the deterministic tool turn, author agreement across events and stored messages, and participant coverage on create, list, get, and update. Exercise paginated history and the token-gated challenge check using the conformance fixtures. Verify coverage against the completed server with `just conformance-py` and the protected-deployment checks.

## 2. Domain and execution

- [x] 2.1 Add immutable author identity to transcript message types and migrate production constructors and fixtures. Test invariant enforcement and verify prompt construction and provider mappings still produce the same inference payloads.
- [x] 2.2 Carry the local CLI human, prepared HTTP input author, and configured agent through both loop modes. Verify prepared input is appended once, backend overrides leave the agent identity intact, and retained messages keep their authors through failure and cancellation in core and runner tests.
- [x] 2.3 Add source-aware producer identity to registry dispatch and thread the resolved identity into tool results in client and native modes. Test equal names from different sources, agent-backed tool registration, native executor-generated diagnostics, and unchanged call linkage in the loop and executor suites.

## 3. Session persistence

- [x] 3.1 Persist authors in the in-memory store and SQLite codecs, append and read paths, including paginated reads. Verify both-store round trips, SQLite reopen, and preservation of typed message content and linkage.
- [x] 3.2 Add the ordered author backfill and extend versioned backup coverage to the prior typed schema. Test upgrades from typed and older schemas, WAL-consistent backup and restore, backup refusal and transactional rollback, and deterministic recovery with missing or reused call IDs and missing agent identity. Document the author migration, legacy approximations, rollback, and future local-owner reassignment in the repository guidance.

## 4. HTTP server and CLI

- [x] 4.1 Register `getMe` in the existing bearer flow and share local viewer resolution with `createTurn`. Preserve the identity when the turn runner reconstructs input. Test protected and auth-disabled viewer responses, invalid credentials and token rotation, strict input rejection, and viewer equality with persisted input. Document the viewer operation in repository guidance.
- [x] 4.2 Map authors into history and SSE DTOs and derive session participants from complete committed history. Add server tests for empty sessions, repeated authors, all session response variants, and history/event author agreement. Verify the contract-visible behavior with the black-box tests from section 1.
- [x] 4.3 Render authors in CLI text and Markdown and retain author data in JSON views and exports. Update the CLI guidance and verify built-in or fallback author labels, reasoning, and tool call display in CLI tests.

## 5. Generated WebUI types and integration checks

- [x] 5.1 Regenerate `web/src/api/schema.d.ts` through `just web-gen`. Verify generation, build, tests, and lint with `just web-gen-check`, `just web-build`, `just web-test`, and `just web-lint`. Keep browser presentation outside this change.
- [x] 5.2 Run `just api-lint`, `just py-lint`, `just py-test`, and `just conformance-py` on the integrated result. For bearer-specific coverage also run the conformance checks against a temporary protected local server with `CONFORMANCE_BASE_URL` and `CONFORMANCE_TOKEN`.
