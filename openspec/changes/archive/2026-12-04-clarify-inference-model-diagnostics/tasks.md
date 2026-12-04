# Tasks

## 1. Contract and HTTP verification

- [x] 1.1 Update `api/openapi.yaml` and relevant turn schemas to describe the scope of `checkBackend`, the configured-model meaning of `Backend.model`, and `model_required` as an open-string backend error kind. Update generated contract artifacts as needed and verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Add HTTP-only conformance cases using controlled catalog and inference fixtures. Verify that a catalog backend without a default still lists models and runs an explicitly bound agent, that public readiness explains its scope, and that a missing choice and an unavailable selected model produce distinct SSE and fetched-turn diagnostics. Gate provider cases on fixture configuration and declared capabilities.

## 2. Backend and runtime diagnostics

- [x] 2.1 Add `model_required` at the inference boundary for Ollama, Reflection, OpenRouter, and llama.cpp. Verify no provider request or model load occurs, an explicit agent binding still wins on each completion, and disabled backends retain their availability error. Confirm the persisted and replayed failure retains its detail and kind while historical `model_not_found` turns remain readable.
- [x] 2.2 Update catalog backend checks for missing defaults and failed configured-default probes. Verify that an unset default yields `ok: false` without network access, the independent catalog can be read, and configured-default checks distinguish a missing entry from authentication, timeout, and malformed-response failures where observable. Cover the Ollama `:latest` path.
- [x] 2.3 Improve selected-model failure details across Ollama, Reflection, OpenRouter, and llama.cpp. Verify an Ollama generic endpoint 404 differs from a model-specific 404, the OpenRouter tools-routing detail survives, and llama.cpp preserves classified source errors across generation, readiness and optional load. Cover a missing local GGUF, absent Hub artifact, download failure and corrupt model with a fake provider or local fixture. Check bounded safe details and single server failure reporting.
- [x] 2.4 Verify that missing configuration is never reported merely because Apple Foundation Models or stub omits `model`. Cover SDK or platform unavailability and the stub success path with existing fixtures, and update Apple readiness text if needed to name the failing prerequisite and action.

## 3. CLI, WebUI, and setup docs

- [x] 3.1 Update `backends check` help and CLI generation guidance. Verify stderr names the correct setting for Ollama and llama.cpp and existing check exit codes remain intact. Document catalog versus default selection in `README.md`, `docs/aodev.example.toml`, and the relevant `AGENTS.md` guidance.
- [x] 3.2 Add the agent-picker hint using catalog capability and model metadata. Verify the model selection, empty and failed catalog states, save with null, an already saved explicit binding, and Apple and stub cases in WebUI tests. Verify System rows and details display the clarified readiness result and allow catalog refresh.

## 4. End-to-end verification

- [x] 4.1 Run the affected Python, HTTP conformance and WebUI suites. Verify the original Ollama scenario from backend metadata through readiness, agent model selection, successful generation, and a subsequent turn with both choices absent, using a controlled Ollama fixture.
