# Tasks

## 1. API contract and conformance cases

- [x] 1.1 Define `patchSystemConfig`, strict partial request and change response schemas, optional GET pending values, ETag and If-Match headers, problem codes, examples, and the write capability in `api/`. Regenerate Python API models with `uv run aodev-devtools api gen-models` and WebUI types with `just web-gen`. Verify `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add capability-gated HTTP conformance cases for bearer access, ETag, missing and stale preconditions, atomic validation errors, no-op, updates, removals, pending values, override reporting, and masked responses. Run write scenarios against disposable writable data using the existing base URL and token conventions. Verify the existing conformance profile skips the write cases and still passes the read suite.

## 2. Managed configuration validation and persistence

- [x] 2.1 Share startup and patch validation for file keys and values. Apply leaf updates and removals to the current managed document, including backend array entries by ID. Add tests for duplicate IDs, kind transitions, hidden invalid values, fallback after removal, and mixed invalid patches.
- [x] 2.2 Reuse the managed lock and persistence primitives for the revision check, candidate validation, no-op detection, publication and backup outcome. Add filesystem tests for concurrent writes and startup, external edits, missing files, explicit file alias protection, atomic failure handling, and ten-version rotation.

## 3. Server routes and reporting

- [x] 3.1 Wire the managed store into regular bootstrap, including the persisted baseline and `--config-no-save` policy. Preserve the read-only conformance profile. Test capability advertisement and denied writes for no-save and unauthorized requests.
- [x] 3.2 Implement GET revision and pending projection, PATCH responses and problems, and CORS header support under the existing origin policy. Test newly staged options, removed options, source overrides, stable startup values and source history, no-op responses, and invalid or stale writes.
- [x] 3.3 Reuse safe redaction and emit managed write audit records. Verify that tests find one record per committed option and one persistence summary, with no credentials in logs or either response, including rejected inputs. Update `AGENTS.md` and configuration docs to describe the staging, precedence, read-only startup policy and audit behavior.

## 4. End-to-end verification

- [x] 4.1 Run `just api-lint`, `just py-lint`, `just py-test`, `just web-gen-check`, `just web-lint`, and `just web-test`. Run `just conformance-py` and the write conformance cases against a disposable regular server. Verify an edited value takes effect after restart and that an explicit file can override it on restart.
