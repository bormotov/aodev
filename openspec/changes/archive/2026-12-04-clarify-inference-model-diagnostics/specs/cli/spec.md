# CLI delta

## MODIFIED Requirements

### Requirement: `aodev backends check` reports backend readiness

`aodev backends check ID` SHALL run the selected backend's readiness check and write a human-readable
result to stderr. It MUST exit with code 0 when the backend reports ready and code 1 when it does not.
An unknown identifier MUST exit with code 2.

#### Scenario: Ready backend

- **WHEN** the selected backend reports ready
- **THEN** stderr contains a success detail
- **AND** the exit code is 0

#### Scenario: Unready backend

- **WHEN** the selected backend reports a failure such as a missing model
- **THEN** stderr contains the failure detail
- **AND** the exit code is 1

#### Scenario: Unknown identifier

- **WHEN** the identifier does not name a configured backend
- **THEN** the command exits with code 2
- **AND** no readiness check runs

#### Scenario: No default on a catalog backend

- **WHEN** a user checks an enabled catalog backend with no configured default
- **THEN** stderr explains that the check verifies the backend default and that an HTTP agent can select a catalog model
- **AND** stderr tells the operator to set `model` in that backend's configuration to check the default
- **AND** the exit code is 1

## ADDED Requirements

### Requirement: Standalone runs explain how to supply a missing model

When a CLI turn fails with `model_required`, `aodev run` and `aodev chat` SHALL identify which backend configuration option can satisfy the requirement.

#### Scenario: A new standalone turn has no model
- **WHEN** a new `run` or `chat` session selects an enabled Ollama, Reflection, or OpenRouter backend without a default
- **THEN** the error tells the user to set `model` for that backend in the effective configuration

#### Scenario: A standalone llama.cpp turn lacks a source
- **WHEN** a standalone turn selects llama.cpp without either source option
- **THEN** the error tells the user to set `model_path` to a GGUF file or `model` to a Hugging Face model ID
