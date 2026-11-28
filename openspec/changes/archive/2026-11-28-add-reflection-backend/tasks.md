# Tasks

## 1. HTTP contract and conformance cases

- [x] 1.1 Add `reflection` to the managed configuration backend kind enum in `api/openapi.yaml` and regenerate the Python DTO and WebUI types using the repository generators. Verify `just api-lint` and `just web-gen-check` pass.
- [x] 1.2 Add capability-gated, HTTP-only conformance coverage for managed configuration and catalog-backed selection that can run with a deterministic Reflection fixture. Verify that a named backend can be staged by revision, that direct credentials are masked in every read and write response, that an omitted credential is preserved, that null clears it, and that a catalog model can be bound to an Agent using the existing routes.

## 2. Reflection inference adapter

- [x] 2.1 Map chat messages and tool declarations, including tool result linkage, text-only history, the missing-reasoning header and explicit model overrides. Verify the emitted requests through an injected HTTP transport.
- [x] 2.2 Parse the SSE response, retaining ordered text and reasoning deltas, collecting usage after finish, and assembling complete indexed tool calls. Add transport-driven tests for interleaved calls, invalid arguments, finalization and release on cancellation or iterator closure.
- [x] 2.3 Implement model listing and the default-model metadata check. Verify empty, populated and malformed catalogs, exact ID preservation, restricted entries, and absent or inaccessible defaults.
- [x] 2.4 Map documented HTTP and in-stream errors and incomplete streams to shared kinds. Verify one attempt per request and use marker values in mocked provider payloads to assert that public errors and logs contain neither credentials nor raw provider data.

## 3. Server, CLI and configuration

- [x] 3.1 Register `reflection`, accept a managed `api_key` with `api_key_env` fallback, preserve credential precedence and validate a nonblank resolved value. Keep all supported options visible when disabled. Add tests for configuration layering, direct and environment credential precedence, masked readback and audit records, credential preservation and clearing, disabled visibility, and absence of provider I/O at startup.
- [x] 3.2 Add a masked, write-only API-key editor in System that leaves an existing secret unchanged when the field is untouched and clears it only on explicit user action. Verify managed PATCH carries only intentional secret changes and GET and audit views never reveal the key.
- [x] 3.3 Document both secure setup paths in `docs/aodev.example.toml` and update the backend summary in `AGENTS.md`. Verify the example parses and a CLI backend check exercises model metadata only when the configured model is present.

## 4. End-to-end verification

- [x] 4.1 Run the conformance cases against a local server with a fixture transport. Create an Agent with a nondefault catalog model and complete a turn that streams reasoning and text, calls a deterministic local tool, and sends the result back to the provider. Verify the tool call ID and model binding across requests and reload the conversation for a follow-up turn.
- [ ] 4.2 Run `just py-lint`, `just py-test`, `just api-lint`, `just web-gen-check`, and the existing Python conformance suite. Confirm that the standard offline profile still completes a stub turn without Reflection credentials.
