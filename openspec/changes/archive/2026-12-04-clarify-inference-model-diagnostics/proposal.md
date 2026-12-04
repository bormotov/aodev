# Proposal

## Why

For a catalog backend such as Ollama, a null inventory model means no backend default is set, even though an agent with an explicit model can generate. Readiness and generation diagnostics currently blur that valid configuration, a request with no effective model, and a selected model the provider cannot supply.

## What Changes

- Explain the scope and result of a backend check, including how to use a catalog backend whose default is unset.
- Report a missing effective model as `model_required` during generation, with guidance appropriate to the backend and entry point. Keep `model_not_found` for a selected model that cannot be resolved.
- Give operators distinct guidance when llama.cpp needs a backend model source and when Apple Foundation Models needs a platform or SDK prerequisite.
- Clarify the agent model picker, the meaning of the inventory model, and the CLI and managed configuration paths in documentation.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `inference-backends` — distinguish model selection requirements from resolution and availability failures and specify catalog backend readiness diagnostics.
- `backend-config` — distinguish an optional backend default from a source required by a particular backend for generation.
- `http-api-contract` — document readiness scope and the additional turn error kind.
- `cli` — explain default-model check results and how to configure the model for standalone commands.
- `webui` — explain model selection and recovery in the agent picker and backend checks.

## Impact

Python adapters, shared backend errors, CLI, the public readiness detail, turn failure diagnostics, generated API descriptions, WebUI, documentation, and tests. The v1 readiness payload, statuses, CLI exit codes, and nullable agent model retain their existing semantics.
