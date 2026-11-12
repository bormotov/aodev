# Proposal

## Why

String-only messages cannot distinguish reasoning from answer text or preserve role-specific invariants and per-call generation metadata. Typed parts and role-specific messages allow reasoning to be stored and displayed while keeping it out of subsequent model prompts.

## What Changes

- **BREAKING:** Replace Python messages and the v1 message and turn-input shapes with role-tagged messages and typed parts; update every repository consumer together.
- Preserve ordered reasoning and text, never replay reasoning to inference, and record generation metadata for each assistant model call.
- Migrate SQLite messages with a verified pre-migration backup; preserve unknown stored parts on round-trip.
- Update backend adapters, streaming events, CLI, contract, conformance, server and the existing WebUI; add deterministic `/think` coverage.
- The user selected WebUI first on the current model, then this retrofit. The existing `add-first-webui-slice` artifacts currently state the opposite and must be reconciled before that work is applied.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agent-loop`: Role-specific messages, typed parts, reasoning isolation and generation metadata.
- `stub-components`: Deterministic reasoning output.
- `inference-backends`: Typed reasoning streams and model identity.
- `llamacpp-backend`: Model identity in completion metadata.
- `session-storage`: Typed message persistence, unknown parts and backed-up migration.
- `cli`: Reasoning visibility and structured exports.
- `http-api-contract`: Breaking message union, typed input and reasoning conformance profile.
- `api-conformance`: Coverage of typed messages and reasoning.
- `http-api-server`: Mapping and serving the updated message contract.
- `webui`: Render typed parts and generation details after the first slice is completed and its spec is synced.

The `webui` capability is specified in the still-pending `add-first-webui-slice`; implementation is gated on its completion and spec synchronization.

## Impact

Touches `py/packages/{core,inference,store,server}`, `api/`, `web/`, docs and `AGENTS.md`. No new dependency is proposed. The supplied request explicitly authorizes a one-time breaking change to the draft v1 contract; this is an exception to the repository's additive-only rule, after which the rule resumes. If external clients exist, stop and redesign compatibility before implementation. Existing `created_at` is already exposed by the current contract and server, contrary to the input's assumption; preserve it, with no new timestamp UI, rather than remove an existing field.

Images, files, inline-tag reasoning parsing, editing, branching and token estimation are out of scope.
