# Tasks

The migration of base e2e scenarios onto the real server is complete in
`simplify-webui-look-and-feel` (the whole suite runs green against the real Python
server with the `conformance`/stub backend). What remains here is the one gap that
change surfaced: generation metadata is thin because the stub reports no
`model`/`finish_reason`/`usage`.

## 1. Deterministic rich generation metadata (stub-components delta)

- [x] 1.1 Extend the stub completion to report a stable model, finish reason and usage, and verify a stub test asserts generation metadata is present on a reply (spec scenario "Generation metadata is present on a reply").
- [x] 1.2 Verify the same request twice reports identical model, finish reason and usage (spec scenario "Generation metadata is deterministic").
- [x] 1.3 Align the loop's `GenerationInfo` across text and tool-call turns and verify a tool-call assistant message carries generation metadata identical across runs (spec scenario "Generation metadata accompanies a tool call").

## 2. Surface rich generation in e2e

- [x] 2.1 Strengthen the chat e2e to assert the generation label includes the model/finish reason (not just the backend id) and verify `just web-e2e` is green against the real server.
- [x] 2.2 Show the finish reason in the conversation generation label, update the `webui` requirement to cover it, and assert it in the unit and e2e tests.

## 3. Integration

- [x] 3.1 Run `just py-lint`, `just py-test`, `just web-lint` and `just web-e2e` and verify all pass.

## Workflow follow-up

- Decide whether the fake server (`scripts/e2e-server.mjs`) is kept for future
  real-timeout edge scenarios or removed now that the suite runs on the real server.
- Archive the change after the project's review requirements are satisfied.
