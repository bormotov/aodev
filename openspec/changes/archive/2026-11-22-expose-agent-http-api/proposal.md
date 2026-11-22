# Proposal

## Why

Agents now have durable identities and configuration, but HTTP clients can only start sessions with inline settings. A shared v1 contract lets clients manage and select agents consistently across the Python MVP and future Rust implementations.

## What Changes

- Add authenticated v1 operations to create, read, list, update, and archive agents. Archived records remain readable.
- Allow session creation by `agent_id` and expose the durable reference alongside the immutable configuration snapshot.
- Keep inline session creation available and deprecate its configuration fields. Accept `model` on that path as a deprecated field, as requested by the change brief. The current HTTP implementation rejects that field.
- Define Problem responses for invalid input, duplicate names, unknown agents, and archived agents.
- Document the operations in OpenAPI, shared schemas, and examples, and cover them with black-box HTTP conformance tests.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agents` gains paginated storage listing and atomic name conflict enforcement for newly managed records.
- `http-api-contract` gains Agent operations and session creation by reference.
- `api-conformance` gains capability-gated Agent lifecycle and session compatibility coverage.

## Impact

The contract changes affect `api/`, the generated API types, and the Python server and stores. The Rust implementation can adopt the same contract when it gains Agent support. Scope excludes skills, roles, project filtering, UI changes, HTTP hard deletion, and removal of inline session creation.
