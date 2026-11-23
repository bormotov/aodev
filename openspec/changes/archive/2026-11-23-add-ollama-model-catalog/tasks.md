# Tasks

## 1. HTTP Contract and Conformance

- [x] 1.1 Add `listBackendModels`, capability metadata, response schemas, examples, and catalog problems in `api/openapi.yaml` and `api/schemas/`. Document the catalog-backed model field and new outcomes for Agent create and patch. Regenerate Python DTOs with `uv run aodev-devtools api gen-models` and WebUI types with `just web-gen`. Verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add capability-gated HTTP conformance checks for list and refresh, schema validation, bearer access, unsupported and unknown backends, and Agent create and session capture. Extend the local conformance launcher with an opt-in, in-memory test setup that points an Ollama adapter at a loopback fixture. Let the tests change tags via a fixture-only HTTP control surface. Verify the default profile still passes and the opt-in run exercises the catalog cases with bearer auth.

## 2. Python Adapter and Generation

- [x] 2.1 Add the optional catalog interface and share the Ollama tags reader with readiness. Cover credentials, timeout, malformed and empty responses, ordering and deduplication, the absent or unready default, and safe readiness output in `test_ollama_backend.py`.
- [x] 2.2 Pass the effective model to `CompletionRequest` and use it in Ollama requests. Verify two concurrent sessions, follow-up completions after tool results, the configured-default fallback for a null binding, a per-turn backend override, and the missing-model error using mocked provider requests.

## 3. Python HTTP Server

- [x] 3.1 Wire the catalog route and capability metadata into `aodev_server/api/app.py`. Replace the backend-path prefix exemption with exact public route matching. Verify bearer enforcement and public list, detail, and readiness compatibility. Cover catalog refresh, no-store, upstream error mapping, and disabled backend behavior in API tests.
- [x] 3.2 Apply live membership validation for new Agent bindings and protect the atomic patch from stale validation. Test available, missing and offline catalog cases, concurrent changes to the backend or effective model, edits that retain an existing binding, and configured/default and inline session behavior.

## 4. WebUI

- [x] 4.1 Add shared catalog query handling and render models in `BackendDetail.tsx` with a labelled Refresh action. Verify loading, empty, successful refresh, failed refresh with retained results, unsupported backends, and independent readiness in WebUI tests.
- [x] 4.2 Use the catalog in `Agents.tsx`. Test creating an Agent with an exact catalog ID, default fallback, backend switching during a pending request, a model removed on refresh, preservation of a historical binding on edit, and legacy backend choices. Run `just web-test` and `just web-lint`.

## 5. Integrated Verification

- [x] 5.1 Exercise a catalog refresh followed by Agent creation, session creation, and a turn through the configured Ollama fixture. Confirm the selected identifier reaches the provider and makes it into the session snapshot. Run `just py-lint`, the Python tests, the standard and catalog conformance profiles, and `just web-build`.
