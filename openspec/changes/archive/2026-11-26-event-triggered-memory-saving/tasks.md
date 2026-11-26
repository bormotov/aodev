# Tasks

## 1. HTTP contract and conformance cases

- [x] 1.1 Add `agent-memory-save-events`, the optional nullable override in Agent create, read, list, and patch, and the managed `memory.save_on_events` key to `api/openapi.yaml`. Regenerate Python models and WebUI types. Verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add HTTP-only conformance cases for true, false, null, create and patch omission, invalid-type atomicity, and staging the system default. Gate feature cases on the relevant capabilities and verify discovery accepts the new capability.

## 2. Settings and persistence

- [x] 2.1 Carry the nullable override through the core agent and snapshot types and both stores. Add the ordered SQLite migration with its verified backup. Test reopening an older database, inherited defaults, and durable explicit values.
- [x] 2.2 Add atomic session activity claims through an opaque committed message boundary. Test duplicate and concurrent claims, stale boundaries, reopen, and bounded reads that exclude later appends.
- [x] 2.3 Wire strict startup configuration, the environment override, and managed configuration reads and staging. Wire Agent create, patch, read, list, and capability discovery. Verify nullable and omitted values in the conformance cases from 1.2, restart and precedence in configuration tests, and unchanged behavior in unsupported profiles. Document the setting and rollback in the example config and repository guidance.

## 3. Shared memory save pass

- [x] 3.1 Reuse the ordinary session memory context and selected tool registry. Build the transient prompt from bounded committed activity and durable-memory guidance. Test that client and native paths expose only eligible memory tools, reject unexpected invocations, preserve scope and provenance, and reuse exact-duplicate handling. Verify that disabled, read-only, tool-less, and non-durable configurations make no save model request.
- [x] 3.2 Add independent time, model-request, and tool-invocation limits and session-correlated logs. Test no-op completion, timeout after a committed write, callback rejection after cancellation, and safe log output. Verify no save artifacts reach the transcript or live backend conversation and no save operation retriggers the pass.

## 4. Runtime boundaries

- [x] 4.1 Schedule the server pass after successful turn finalization in `TurnRunner`. Test terminal SSE and later turn admission while saving, coalescing rapid eligible boundaries, exclusion of later messages, captured settings, bounded shutdown, and preservation of turn outcome on save failure.
- [x] 4.2 Run the shared pass at successful persistent `run` exit and typical `chat` exit via EOF or blank line. Test one pass per exit, unchanged stdout and exit codes, and no pass for an empty or failed invocation. Document the current triggers and the hook required before future harness-managed context reduction.

## 5. Integration verification

- [x] 5.1 Run `just py-lint`, `just py-test`, `just api-lint`, and `just web-gen-check`. Run the HTTP conformance cases against an isolated regular server with durable memory and verify that the deterministic conformance profile still passes with unsupported cases gated off.
