# Tasks

## 1. Contract and conformance

- [x] 1.1 Extend `api/openapi.yaml` for the managed `openrouter` kind and document the `openrouter-backend` Info capability. Update credential descriptions and regenerate the affected Python and WebUI types. Verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add capability-gated HTTP conformance cases for first-start discovery with a legacy TOML and managed staging against a disposable regular server. Assert that Info advertises support before an entry exists, the staged key stays masked, the environment reference remains readable, invalid updates preserve the revision, and runtime discovery changes only after restart. Keep the conformance checks HTTP-only and use the fixture launcher to control process setup.
- [x] 1.3 Add a deterministic upstream fixture and capability-gated HTTP conformance for model discovery, readiness and streamed turns. Exercise an agent selecting a catalog model, a client tool call and its follow-up, and a terminal provider error. Assert backend and turn results through the existing endpoints.

## 2. Inference and server configuration

- [x] 2.1 Implement the async OpenRouter chat adapter and text/tool projection. Use recorded or synthetic HTTP responses to verify request mapping, textual reasoning, SSE keepalives, repeated terminal reason in the usage frame, and one final chunk.
- [x] 2.2 Verify indexed tool assembly and call ID preservation with interleaved fragments, then exercise truncated streams, malformed calls, terminal errors, credential rejection, rate limits and cancellation. Assert that a failed stream emits no tool calls and exposes only safe diagnostics.
- [x] 2.3 Add the text model catalog and non-generating readiness checks. Cover exact IDs, duplicates, missing default, an absent model, bad credentials, and a request model overriding the configured model through injected HTTP transport.
- [x] 2.4 Register the kind for CLI and regular server and wire startup option validation, credential precedence, masked projections, disablement, and Info discovery. Verify legacy and missing TOML startup, both credential sources, blank credentials, disabled entries, and the absence of upstream traffic during startup in server and CLI tests.
- [x] 2.5 Add TOML examples and setup instructions to the existing configuration documentation and update AGENTS.md. Verify the documented settings against the startup validation tests and describe the model selection requirement for tool-enabled agents.

## 3. WebUI setup

- [x] 3.1 Add capability-gated OpenRouter setup to System → Backends. In WebUI tests, verify visibility when old or missing TOML yields no OpenRouter entry, file-based instructions in read-only mode, and omission against older servers.
- [x] 3.2 Add the revision-checked create form and pending rendering. Verify exact PATCH payloads for direct key and environment reference, collision and stale-revision handling, masked readback after refresh, and use of the existing backend group and model picker once the server reports the configured backend.

## 4. Integration verification

- [x] 4.1 Run the OpenRouter fixture-backed conformance cases and focused Python and WebUI suites. Exercise the legacy TOML upgrade sequence through System setup, managed save, restart, backend and model selection, and one streamed fixture turn. Verify that the secret stays masked across the flow.
