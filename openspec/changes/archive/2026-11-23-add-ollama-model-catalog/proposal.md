# Proposal

## Why

An Ollama instance can serve several models, but aodev currently exposes only the backend's configured default. Users need to see the models available on each instance, refresh the list after it changes, and create an agent that actually runs with the chosen model.

## What Changes

- Expose a read-only model catalog for supported backends. Ollama supplies model identifiers from its configured instance.
- Show the catalog on the System backend detail page with a Refresh action. Use the same catalog in the agent model picker.
- Accept catalog model identifiers in existing Agent write operations and use the session's captured model for Ollama generation.

## Capabilities

### New Capabilities

### Modified Capabilities

- `inference-backends` gains Ollama model discovery and per-request model selection.
- `http-api-contract` gains a backend catalog operation and expands explicit Agent model bindings.
- `webui` gains a refreshable catalog and dynamic model choices in the Agent form.
- `api-conformance` covers discovery, refresh, and Agent selection through HTTP.

## Impact

Changes affect the v1 OpenAPI contract and generated types, the Python Ollama adapter and HTTP server, model selection in the Python agent loop, and the WebUI Agent and System backend detail pages. Existing Agent and session model fields carry the selection.
