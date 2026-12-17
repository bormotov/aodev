# Tasks

## 1. Contract, catalog metadata and documentation

- [x] 1.1 Add `opencode` to the managed backend-kind enums in `api/openapi.yaml` (system config patch and configuration plan update fields), add `opencode-backend` to the Info capability enum, and mirror both in `api/schemas/`. Verify `just api-lint` passes.
- [x] 1.2 Regenerate the WebUI API types with `just web-gen` and verify `just web-gen-check` passes.
- [x] 1.3 Add the `opencode` option entries (`enabled`, `base_url`, `model`, `connect_timeout`, `read_timeout`, `api_key`, `api_key_env`) and the `opencode-backend` capability to `devtools/src/aodev_devtools/system_catalog_policy.json`, regenerate the system description, and verify `just api-lint`.
- [x] 1.4 Document the opt-in `opencode` entry in `docs/aodev.example.toml` and the kind list in `docs/configuration.md`; verify the example loads with `uv run pytest py/packages/server/tests/test_config.py`.

## 2. Inference adapter

- [x] 2.1 Extract the provider-neutral SSE decoding, usage validation, finish handling and indexed tool assembly from `aodev_inference/openrouter/streaming.py` into a shared module with reasoning and error hooks; verify the existing OpenRouter suite passes unchanged.
- [x] 2.2 Add the `aodev_inference/opencode/` package with `OpenCodeParams` (`base_url` default `https://opencode.ai/inference`, optional `model`, positive timeouts), the Bearer HTTP client with disabled redirects, and the chat request projection (shared messages/tools, `stream: true`, sampling fields, `x-opencode-session` from `conversation_id`); verify emitted requests through an injected transport.
- [x] 2.3 Implement the streamed completion: ordered text and reasoning deltas, usage, model identity, one final chunk, deferred complete tool calls, failure on malformed or truncated streams, and release of the response on cancellation or iterator closure; verify each case with transport-driven tests.
- [x] 2.4 Implement the model catalog from `GET /v1/models` (exact sorted deduplicated chat IDs) and readiness (unset default, accepted credential with present default, rejected credential, absent default, malformed catalog); verify each case with injected responses.
- [x] 2.5 Map HTTP, in-stream and transport failures to the shared error kinds with fixed local details and status/code-only diagnostics; verify one attempt per request and that marker credentials or provider payload text never appear in public errors or logs.

## 3. Server and configuration

- [x] 3.1 Share the hosted credential resolution in `backends.py`, register an `opencode` factory with its allowed keys, and add the kind to `config_validation.py` (`_BACKEND_FIELDS`, credential-required kinds, parser map); verify TOML layering, direct-over-environment precedence, blank or missing credentials, wrong-kind options, disabled entries, and no startup network traffic in server and CLI tests.
- [x] 3.2 Advertise `opencode-backend` in Info for regular servers and keep it absent in the conformance profile, following `openrouter-backend`; verify the capability list and the managed PATCH readback, masking and audit records for a staged `opencode` entry.

## 4. WebUI

- [x] 4.1 Add `opencode` to the Backends add dialog fields, credential kinds and default environment name, and to the ConfigurationSection kind list gated by `opencode-backend`; verify with WebUI tests that the kind is offered only when advertised and that the exact PATCH payload carries the chosen credential source and model.

## 5. HTTP conformance and integration

- [x] 5.1 Add a deterministic OpenCode fixture (model list, streamed chat with reasoning, an indexed tool call and its follow-up, a terminal error) to `scripts/conformance_py.py` and wire an environment-gated profile.
- [x] 5.2 Add HTTP-only conformance cases in `api/conformance/tests/test_opencode_backend.py` for catalog, readiness, a streamed turn with a client tool call, a terminal error, and managed staging with masked credentials; verify they pass against the fixture profile.
- [x] 5.3 Run `just py-lint`, `just py-test`, `just web-lint`, `just web-test`, `just api-lint`, `just web-gen-check`, and the OpenCode fixture-backed conformance profile; confirm the offline stub profile still completes a turn.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
