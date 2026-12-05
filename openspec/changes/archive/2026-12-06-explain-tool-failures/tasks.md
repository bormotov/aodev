# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Update the `tool.returned` text description and failed-tool example in `api/openapi.yaml`. Refresh affected generated contract artifacts with the repository generators and verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Extend the HTTP-only conformance test for the resolved `/tool fail example` failure. Assert a specific safe cause, matching text in the event and persisted message, consistent call ID and authorship, and `tool.returned` before terminal `tool_error`. Define a deterministic safe cause for the reserved conformance tool and verify the test exercises it once the runtime change lands.

## 2. Executor and tool diagnostics

- [x] 2.1 Add the core safe diagnostic contract and shared formatting used by client and native execution. Update lookup, eligibility and resumable `ask_user` failure handling in the same group. Add core regressions for known and unexpected errors, UTF-8 bounds and line normalization, absence of raw exception text, later client model input, native callback delivery, batch skips, and malformed `ask_user` without suspension. Run the affected core tests.
- [x] 2.2 Supply safe workspace reasons in `workspace.py` and common argument validation. Cover absent and ambiguous `edit` matches, a missing file, permission or workspace path failures, and `exec` or `shell` launch failures. Verify known failures produce distinct replies without echoing inputs, file behavior is preserved, and a normal nonzero process exit remains a tool result. Run the affected server tests.
- [x] 2.3 Adopt safe diagnostics for expected failures in memory, Skill, system, change-plan and integration tool adapters where the cause is known. Give the reserved conformance `fail` tool its deterministic safe reason. Verify representative validation and service failures through adapter tests with no raw values, credentials or upstream response bodies in replies.

## 3. End-to-end verification

- [x] 3.1 Run `just conformance-py` and verify a regular chat round trip with a controlled workspace tool failure. Check that the live and reopened transcript show the same cause and that the next client-mode model request receives the persisted explanation.
