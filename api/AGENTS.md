# API development

Follow the root [contract-first workflow](../AGENTS.md#contract-first-workflow)
and [API conventions](CONVENTIONS.md).

Conformance tests must be implementation-agnostic: they take a base URL (`CONFORMANCE_BASE_URL`) and
speak HTTP only. The `aodev-conformance` member depends on an HTTP client and a test runner and
**nothing from this repo**; it must never import `py/` or `rs/` code. Tests for features an
implementation does not support yet are gated by declared capabilities, not deleted.

Streaming (agent output, tool calls, events) is part of the contract. Specify the transport and event
schema in `api/` before implementing it.

Rules for changing the API contract:

- Evolution inside `v1` is additive only: new response fields, event types and content part types MAY
  be added; clients MUST ignore unknown ones.
- Request bodies are strict (`additionalProperties: false`); unknown request fields are rejected.
- A breaking change requires a new API version (e.g. `/v2`), not a change within `v1`.
- `just api-lint` must pass: it validates `api/openapi.yaml` is OpenAPI 3.1, every `$ref` resolves,
  every example validates against its schema, every conformance `operationId` exists, and the
  installed system description matches a fresh generation (`aodev-devtools api gen-system-info`).

Regenerate the installed system description from the repository root with
`uv run --package aodev-devtools aodev-devtools api gen-system-info`.
Use `just web-gen` and `just web-gen-check` for TypeScript.
See [testing](../docs/testing.md) for capability-specific conformance runs.
