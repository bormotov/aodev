# Proposal

## Why

Skills are persistent core resources, but HTTP clients cannot manage them or inspect agent attachments and session captures. An explicit shared contract lets the Python server and future Rust implementation expose the same behavior.

## What Changes

- Add authenticated Skill create, read, paginated list, update, and delete operations.
- Add skill references to Agent responses and create/patch requests, and full captured skill values to session configuration responses.
- Define validation, unknown-resource, duplicate-name, and attached-skill deletion problems using the existing error format.
- Enforce global, case-sensitive Skill name uniqueness for managed writes after trimming all leading and trailing whitespace as Python `str.strip()` does.
- Update OpenAPI, shared schemas, examples, documentation, generated clients, and HTTP conformance coverage.
- Roles, project filtering, file import/export, and UI changes are outside this change.

## Capabilities

### New Capabilities

### Modified Capabilities

- `http-api-contract`: Skill operations, attachment requests, captured response values, and problem codes.
- `skills`: Atomic managed name uniqueness and deletion constraints.
- `api-conformance`: Capability-gated Skill lifecycle, attachment, snapshot, and error coverage.

## Impact

Implementation will affect `api/`, core store interfaces and errors, both Python stores, server handlers and DTO mapping, conformance tests, and generated WebUI API types. The current Skill store permits duplicate names and returns an unpaginated tuple, so managed name checks and cursor listing need store support. Existing session captures remain authoritative, including after live Skill changes or deletion.
