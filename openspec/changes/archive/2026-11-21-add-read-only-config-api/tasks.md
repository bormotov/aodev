# Tasks

## 1. API contract and conformance

- [x] 1.1 Define protected `getSystemConfig` and `getSystemConfigSources` operations in `api/openapi.yaml`, add their JSON Schemas and validated examples, and extend the Info capability schema. Document option key segments, backend IDs, source labels, null values, masking, and source usage in the contract. Regenerate Python DTOs with `uv run aodev-devtools api gen-models` and WebUI contract types with `just web-gen`. Verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add capability-gated HTTP conformance tests under `api/conformance/` for both response schemas, managed path agreement, ordered sources, option provenance consistency, and the bearer challenge when authentication is enabled. Verify with `just conformance-py` once the server routes are wired.

## 2. Startup capture

- [x] 2.1 Record ordered startup sources and per-option winning layers in the existing managed resolver, including early data-dir selection and genuine CLI assignments. Extend managed configuration tests to cover first startup, identical assignments, file ordering and repeated paths, environment fallback, and backend kind replacement.
- [x] 2.2 Build the structured public snapshot from resolved settings and loader defaults. Test optional nulls, the derived DB path, backend key paths, and masking in the serialized payload, including URL credentials, unsafe structured data, and preservation of environment reference names.
- [x] 2.3 Include the safe startup eligibility reason for disabled components using the recorded Apple backend outcome. Test a forced unsupported-platform outcome without Apple hardware and verify the option values and sources survive unchanged by the runtime check.

## 3. HTTP delivery and integration

- [x] 3.1 Pass the snapshot through `aodev serve` into `create_app`, register both GET routes as protected, and advertise the capability when the routes are available. Extend server tests for authorized and unauthorized requests, auth-disabled access, missing snapshot capability behavior, and the existing inventory response.
- [x] 3.2 Exercise actual serve bootstrapping with layered inputs, then change a startup file and confirm both HTTP responses stay stable. Document the endpoints, their capability, and their startup semantics in `AGENTS.md`.
- [x] 3.3 Run `just api-lint`, `just py-lint`, `just py-test`, `just conformance-py`, and `just web-gen-check`. Verify the bearer-protected conformance cases against a supporting server with authentication enabled and run `just web-lint` and `just web-test` for the regenerated client types.
