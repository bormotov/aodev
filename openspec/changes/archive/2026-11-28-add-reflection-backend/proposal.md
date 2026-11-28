# Proposal

## Why

Operators need to run aodev agents against models hosted by Reflection AI. The hosted API supports streamed chat and function calls, so it can serve both CLI conversations and existing HTTP sessions. [Reflection API compatibility](https://developers.reflection.ai/openai-compatibility.md)

## What Changes

- Add an opt-in `reflection` inference backend kind for the hosted Reflection API, with a credential configurable through the System UI or an environment variable and an optional default model.
- Stream assistant text, reasoning and token usage, and pass complete function calls to the existing agent loop.
- Expose live model discovery and readiness through existing backend operations. Agents can select an available model by its exact provider ID.
- Show Reflection and its supported settings in System even when the backend is disabled. Add a masked secret input that stages its API key in managed configuration, while retaining environment-backed setup. A fresh installation continues to select the offline stub by default.

## Capabilities

### New Capabilities

### Modified Capabilities

- `backend-config` covers registration, validation and credential resolution for the new kind.
- `inference-backends` covers Reflection streaming, model discovery, readiness and failure handling.

## Impact

The Python inference and server packages, the managed configuration OpenAPI schema and generated models, integration and conformance checks, and setup documentation are affected. Existing backend, Agent and turn endpoints carry the new provider through their current interfaces.
