# Proposal

## Why

Agents can pause a turn for structured input, but HTTP clients cannot discover the pending request or provide a response. A language-neutral v1 contract lets clients reconnect, recover the prompt and resume the same turn across single-host and future cluster deployments.

## What Changes

- Add a session waiting indicator and an authenticated operation to retrieve pending structured input.
- Add authenticated operations to answer or decline a request. Both resume the original turn and use existing problem documents for validation and conflicts.
- Publish request and resolution events on the session's existing turn event stream, including the request ID and ordered questions with options.
- Define the payload and lifecycle in OpenAPI and shared schemas, and cover them with capability-gated HTTP conformance tests.
- Keep UI changes, plan approvals, voice and other client-specific presentation outside this change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agent-user-input` gains an explicit decline outcome that resumes the original turn.
- `session-storage` records resolution atomically and supports stable conflict responses for resolved requests.
- `http-api-contract` defines discovery, waiting state, answer and dismissal operations, event payloads and errors.
- `http-api-server` connects authenticated clients to the durable interaction lifecycle and existing SSE transport.
- `api-conformance` verifies the structured input workflow over HTTP.

## Impact

The contract changes cover `api/openapi.yaml` and `api/schemas/`. The Python HTTP layer, runner and session store will expose the existing durable wait and add the decline transition. Generated contract types will reflect the new schema. The Rust and WebUI implementations can adopt the feature through the advertised capability without changing their current behavior.
