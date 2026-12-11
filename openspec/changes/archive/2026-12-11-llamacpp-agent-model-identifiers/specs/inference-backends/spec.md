# Spec Delta

## MODIFIED Requirements

### Requirement: Generation distinguishes a missing model choice

Ollama, Reflection, and OpenRouter SHALL fail with `model_required` if both the effective turn model and backend default are absent. llama.cpp SHALL fail with `model_required` only if the effective turn model and both backend `model_path` and `model` are absent. The failure SHALL identify the applicable source of the required model.

#### Scenario: Catalog backend needs a model for this turn

- **WHEN** neither the agent nor the backend supplies a model
- **THEN** generation fails before contacting the provider and explains that the agent may select a catalog model or inherit a configured backend default

#### Scenario: llama.cpp needs a model source

- **WHEN** an enabled llama.cpp backend has no effective turn model, no `model_path`, and no `model`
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
