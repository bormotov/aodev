# Inference backends delta

## MODIFIED Requirements

### Requirement: The Ollama backend streams completions over HTTP

The `ollama` kind SHALL send a chat request to the configured `base_url` with the effective model
for the turn and stream newline-delimited JSON responses. Text fragments MUST be emitted as text deltas and the stream MUST
end with exactly one final chunk carrying a finish reason and optional token usage.

#### Scenario: Streamed text

- **WHEN** the server streams several content fragments followed by a done message
- **THEN** the backend emits one text delta per fragment in order
- **AND** the stream ends with exactly one final chunk

#### Scenario: Token usage

- **WHEN** the server reports prompt and completion token counts
- **THEN** the final chunk carries those counts

### Requirement: Ollama failures are classified

The backend MUST translate transport and protocol failures into the shared backend error kinds:
`unavailable` for connection refused or DNS failure, `timeout` for an idle read timeout,
`model_not_found` when the provider identifies the requested model as missing, `rejected` for other HTTP 4xx, `server_error` for HTTP 5xx, and
`bad_response` for malformed or truncated streams. The error detail MUST name which timeout fired.

#### Scenario: Missing model

- **WHEN** the server answers that the configured model is not available
- **THEN** the backend raises an error of kind `model_not_found`

#### Scenario: Connection refused

- **WHEN** no server listens at the configured address
- **THEN** the backend raises an error of kind `unavailable`

#### Scenario: Idle timeout

- **WHEN** the server stops sending data for longer than the read timeout
- **THEN** the backend raises an error of kind `timeout`
- **AND** the detail identifies the read timeout

#### Scenario: Truncated stream

- **WHEN** the response ends before a final chunk arrives
- **THEN** the backend raises an error of kind `bad_response`

#### Scenario: HTTP status mapping

- **WHEN** the server returns a 4xx or 5xx status without a model-specific failure
- **THEN** the backend raises `rejected` or `server_error` respectively

#### Scenario: Chat route returns a generic 404

- **WHEN** the response gives no evidence that Ollama rejected the selected model
- **THEN** the diagnostic tells the operator to verify the endpoint and gives the HTTP status without provider response text

### Requirement: The backend reports readiness

The backend SHALL expose a readiness check returning whether the server answers and whether the
configured default model is available locally when a default is set, with a human-readable detail
on failure. A missing default SHALL use the catalog backend readiness diagnostic. The check MUST
NOT load or generate with the model.

#### Scenario: Ready backend

- **WHEN** the server answers and the configured model is present
- **THEN** the readiness check reports success

#### Scenario: Model missing

- **WHEN** the server answers but the configured model is absent
- **THEN** the readiness check reports failure with a detail naming the model

### Requirement: Ollama exposes a live model catalog
Ollama model discovery SHALL read the configured instance's `/api/tags` with the backend's credentials and timeouts. It SHALL return distinct model identifiers in stable lexical order, retaining tags and case. Discovery SHALL require neither a configured default model nor a successful readiness check and SHALL perform no model load or generation.

#### Scenario: Catalog is available without a ready default
- **WHEN** the provider lists models and the configured default is absent or unset
- **THEN** discovery returns the listed identifiers
- **AND** the readiness result describes the configured default or explicitly reports that no default was checked

#### Scenario: The provider has no models
- **WHEN** Ollama successfully returns an empty model list
- **THEN** discovery succeeds with an empty list

#### Scenario: The catalog cannot be read
- **WHEN** the request fails or the response violates the catalog shape
- **THEN** discovery reports a failure

### Requirement: Reflection exposes its current model catalog and readiness

Reflection SHALL publish case-sensitive provider model IDs in sorted, deduplicated order through the existing model catalog, independently of readiness and the default model. Readiness SHALL check access to the configured default, when set, using model metadata without generating. Each completion SHALL use the effective turn model if present, then the configured default.

#### Scenario: Discover models without a default

- **WHEN** Reflection returns a valid model list and no default model is configured
- **THEN** the catalog succeeds, including when the list is empty
- **AND** readiness reports that no default was checked and a completion without a model reports `model_required` without contacting Reflection

#### Scenario: Use a model selected by an agent

- **WHEN** an agent uses a model selected from the live catalog
- **THEN** every provider request in its turn, including after tool results, uses that exact model ID without changing the backend default

#### Scenario: Default model is unavailable

- **WHEN** the model metadata check reports that the default is missing or inaccessible
- **THEN** readiness reports failure with a safe diagnostic

### Requirement: OpenRouter exposes models and readiness

OpenRouter SHALL serve sorted, deduplicated provider model IDs through the existing backend catalog. Each completion SHALL use the effective turn model, then the configured default. When a default is configured, readiness SHALL check credentials and the default's catalog presence without generating.

#### Scenario: No default model is configured

- **WHEN** an enabled credentialed OpenRouter backend has no default model
- **THEN** model discovery remains available and an agent can generate with an explicitly selected catalog model
- **AND** the readiness check reports that no default was checked and a completion without any model fails with `model_required` before contacting OpenRouter

#### Scenario: An enabled entry has a default model

- **WHEN** its credential is accepted and the exact configured model ID appears in the catalog
- **THEN** the readiness check reports success without sending a completion request

#### Scenario: An operator checks or opens the catalog of a disabled entry

- **WHEN** the OpenRouter entry is configured-disabled
- **THEN** readiness and catalog responses report unavailability without contacting OpenRouter

## ADDED Requirements

### Requirement: Catalog backend checks identify an unset default

A readiness check for an enabled Ollama, Reflection, or OpenRouter backend without a default SHALL report `ok: false` with a detail explaining that the check did not verify the provider or any model. The detail SHALL explain that an agent can select a model from the catalog, or the operator can set a backend default.

#### Scenario: Catalog backend without a default
- **WHEN** a caller checks an enabled catalog backend whose default is unset
- **THEN** the detail identifies the missing default and gives both configuration paths
- **AND** the check makes no provider request and does not imply that the backend or catalog is unavailable

#### Scenario: Configured default cannot be resolved
- **WHEN** a readiness probe determines that the configured default is unavailable in its catalog or metadata lookup
- **THEN** the detail identifies the configured default as the target and tells the operator to verify or change it

#### Scenario: The readiness probe itself fails
- **WHEN** a configured default cannot be checked because the provider is unreachable, rejects credentials, times out, or returns malformed metadata
- **THEN** the detail describes the probe failure where distinguishable and avoids asserting that the selected model is missing

### Requirement: Generation distinguishes a missing model choice

Ollama, Reflection, and OpenRouter SHALL fail with `model_required` if both the effective turn model and backend default are absent. llama.cpp SHALL fail with `model_required` if neither backend `model_path` nor backend `model` is set. The failure SHALL identify the applicable source of the required model.

#### Scenario: Catalog backend needs a model for this turn
- **WHEN** neither the agent nor the backend supplies a model
- **THEN** generation fails before contacting the provider and explains that the agent may select a catalog model or inherit a configured backend default

#### Scenario: llama.cpp needs a model source
- **WHEN** an enabled llama.cpp backend has neither `model_path` nor `model`
- **THEN** its check reports that the operator must set one of those backend options
- **AND** generation fails with `model_required` before loading or downloading a model

#### Scenario: A selected model cannot be used
- **WHEN** the provider reports the selected model missing or inaccessible, or llama.cpp cannot find the selected file or artifact
- **THEN** the failure retains `model_not_found` under the backend's existing resolution rules
- **AND** the detail identifies which model or source to verify, with safe context
- **AND** a generic endpoint, credential, transport, or load failure retains the applicable existing error rather than being reported as a missing model choice

#### Scenario: Apple or stub uses its platform or built-in model
- **WHEN** an Apple Foundation Models or stub backend has no configured model
- **THEN** it can use its normal model without a configuration error
- **AND** an Apple platform, SDK, or availability issue identifies the failing prerequisite instead of asking for a model selection
