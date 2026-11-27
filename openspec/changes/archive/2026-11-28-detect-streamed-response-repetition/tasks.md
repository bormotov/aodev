# Tasks

## 1. API contract and conformance

- [x] 1.1 Update `api/openapi.yaml` and the standalone event, message, turn, and configuration schemas for the additive capability, interruption event and generation metadata, failure reason and source, and threshold patch fields. Document replay, transcript recovery, and the existing explicit cancellation behavior. Verify with `just api-lint` and regenerate and check the WebUI bindings with `just web-gen` and `just web-gen-check`.
- [x] 1.2 Add capability-gated black-box tests in `api/conformance` for the reserved `/repeat` fixture, SSE order and replay, text and reasoning preservation, the durable interruption object, failed turn attribution, and a subsequent turn that the user starts. Verify that the tests use HTTP and contract schemas only and fail if the interruption event or stored metadata is omitted.

## 2. Shared detection and generation stop

- [x] 2.1 Implement bounded exact matching in the Python core. Verify the configured minimum and repeat count, the maximum period, Unicode, rechunking and within-chunk cutoff, rejection of regrouped short periods and near matches, and resets across part, tool-call, and completion boundaries.
- [x] 2.2 Mark genuinely incremental output in the Ollama, llama.cpp, and Apple Foundation Models adapters. Exercise early close with controlled streams and verify the HTTP response closes, the local worker stops, and the native SDK conversation is discarded. Verify that batch output exposed as deltas bypasses the detector.
- [x] 2.3 Integrate the detector in both `AgentLoop` stream paths. Verify the partial typed content and interruption metadata, earlier tool history retention, native callback cleanup, no pending client tool execution, missing final provider metadata, one terminal outcome, and no backend call after detection. Keep ordinary final-chunk validation and task cancellation covered.

## 3. Durable history and HTTP runner

- [x] 3.1 Extend assistant generation encoding and decoding to round-trip interruption data in both stores. Omit the optional key for ordinary writes. Verify legacy rows, reopen and pagination, and the documented rollback procedure against a copy of the database.
- [x] 3.2 Add guarded atomic interruption finalization for both turn stores. Verify rollback on failure, stale append protection, terminal race outcomes, and idempotence after a successful commit.
- [x] 3.3 Wire interruption finalization, event mapping, and capability reporting in the HTTP runtime. Add the conformance backend fixture. Verify the event and failed status become visible after commit, retention expiry and restart leave the history readable, a cancellation or event-limit failure can win before commit, and a late cancellation cannot split the published interruption and terminal events.

## 4. Configuration and CLI

- [x] 4.1 Wire the two startup options through managed configuration, environment, server snapshots and PATCH, and the CLI composition path. Document them in `docs/aodev.example.toml` and the repository configuration guidance. Verify defaults, precedence, strict validation, pending changes and removal, and restart behavior with focused configuration tests.
- [x] 4.2 Wire standalone and CLI persistence and reporting for the core interruption outcome. Verify that `run` and `chat` retain partial output in their session, report the interruption through the existing failure channel, and keep the sample out of log and error details.

## 5. Integrated verification

- [x] 5.1 Run `just py-test`, `just api-lint`, `just web-gen-check`, and `just conformance-py` against a running conformance server. Confirm the explicit cancellation and ordinary tool-turn cases pass alongside the new conformance scenario.
- [x] 5.2 Exercise representative long tables, code, lists, short-period output, and known or recorded model loops under the proposed defaults. Record outcomes and detector time and memory on long streams under default and maximum settings to support tuning.
